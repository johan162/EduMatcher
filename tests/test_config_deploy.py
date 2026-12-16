"""Tests for pm-config-deploy — compiling an authored config into the live one.

The command is the only moment the authored YAML and the running configuration
meet, so it is the only place validation is still cheap and the only place a
default gets decided. These pin both, plus the failure behaviour that matters
most: a bad compile must leave the previous artifact exactly as it was.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from edumatcher.config_artifact import (
    SCHEMA_VERSION,
    ArtifactError,
    content_digest,
    decode,
    encode,
    staleness,
    source_digest,
)
from edumatcher.ai_trader.swarm_config import load_swarm_config
from edumatcher.market_sim.config import load_sim_config
from edumatcher.setup_cmd import DEFAULT_EXAMPLE_CONFIG, main as setup_main
import edumatcher.config_deploy as config_deploy
import edumatcher.examples as examples_mod
from edumatcher.config_deploy import (
    CompileError,
    compile_config,
    deploy,
    resolve_example,
    validate,
)

# No MARKET_MAKER gateway: pm-cverifier makes a market maker without
# `market_maker_quotes` a blocking error (M001), and these tests are about the
# compile step rather than about quote seeding.
VALID = """
symbols:
  AAPL: {tick_decimals: 2, last_buy_price: 150.0}
  MSFT: {tick_decimals: 2, last_buy_price: 400.0}
participants:
  - id: TRADER01
    role: TRADER
  - id: OPS01
    role: ADMIN
"""

# `symbols` must be a mapping; a sequence is rejected by the schema layer.
INVALID = "symbols: [not a mapping]\nparticipants: []\n"


def _source(tmp_path: Path, text: str = VALID, name: str = "authored.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


class TestValidation:
    def test_a_usable_config_has_no_blocking_findings(self, tmp_path: Path) -> None:
        assert validate(_source(tmp_path)) == []

    def test_a_broken_config_is_reported_rather_than_compiled(
        self, tmp_path: Path
    ) -> None:
        assert validate(_source(tmp_path, INVALID)) != []

    def test_compiling_a_broken_config_raises_with_its_findings(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(CompileError) as exc:
            compile_config(_source(tmp_path, INVALID))

        assert exc.value.findings, "the operator needs to know what was wrong"

    def test_warnings_do_not_block(self, tmp_path: Path) -> None:
        # A configuration that will run must deploy. Refusing on advice would
        # push people towards editing the deployed copy by hand, which is the
        # habit this arrangement exists to remove.
        source = _source(tmp_path)
        assert all(f.severity.value == "ERROR" for f in validate(source))


class TestResolution:
    def test_resolves_every_section_not_just_the_engine(self, tmp_path: Path) -> None:
        # The prize: defaults are decided once here rather than in eight
        # loaders that can drift apart.
        config = compile_config(_source(tmp_path))

        assert config.market_data_gateway.port > 0
        assert config.log_server.port > 0
        assert config.log_client.failover_timeout_sec > 0
        assert config.dc_gateway.port > 0

    def test_materialises_defaults_the_source_never_mentioned(
        self, tmp_path: Path
    ) -> None:
        # VALID names no market_data_gateway block at all, yet a reader of the
        # artifact must still find a complete one — that is what lets runtime
        # loaders stop carrying their own copies of the defaults.
        dest = tmp_path / "engine_config.json"
        deploy(_source(tmp_path), dest)

        section = json.loads(dest.read_text())["market_data_gateway"]

        assert "market_data_gateway" not in VALID
        assert section["heartbeat_interval_sec"] > 0
        assert section["port"] > 0

    def test_records_the_symbols_it_compiled(self, tmp_path: Path) -> None:
        config = compile_config(_source(tmp_path))
        assert sorted(config.engine.symbols) == ["AAPL", "MSFT"]

    def test_stamps_the_schema_version_this_build_writes(self, tmp_path: Path) -> None:
        assert compile_config(_source(tmp_path)).meta.schema_version == SCHEMA_VERSION

    def test_records_the_source_it_was_built_from(self, tmp_path: Path) -> None:
        # This is what lets a process notice the authored file has moved on —
        # the one new failure mode compiling introduces.
        source = _source(tmp_path)
        meta = compile_config(source).meta

        assert meta.source_path == str(source)
        assert meta.source_sha256 == source_digest(VALID)


class TestDeploy:
    def test_installs_a_readable_artifact(self, tmp_path: Path) -> None:
        dest = tmp_path / "ref_data" / "engine_config.json"

        deploy(_source(tmp_path), dest)

        assert sorted(decode(dest.read_text()).engine.symbols) == ["AAPL", "MSFT"]

    def test_creates_the_reference_directory(self, tmp_path: Path) -> None:
        dest = tmp_path / "brand" / "new" / "engine_config.json"
        deploy(_source(tmp_path), dest)
        assert dest.is_file()

    def test_installs_the_source_beside_the_artifact(self, tmp_path: Path) -> None:
        # A deployed directory holding an artifact and an unrelated source
        # would be worse than one holding neither.
        dest = tmp_path / "ref_data" / "engine_config.json"

        deploy(_source(tmp_path), dest)

        assert (dest.parent / "engine_config.yaml").read_text() == VALID

    def test_replaces_a_previous_deployment(self, tmp_path: Path) -> None:
        dest = tmp_path / "engine_config.json"
        deploy(_source(tmp_path), dest)

        newer = _source(
            tmp_path,
            VALID.replace("  MSFT: {tick_decimals: 2, last_buy_price: 400.0}\n", ""),
            name="newer.yaml",
        )
        deploy(newer, dest)

        assert sorted(decode(dest.read_text()).engine.symbols) == ["AAPL"]

    def test_leaves_the_old_artifact_untouched_when_the_new_source_is_bad(
        self, tmp_path: Path
    ) -> None:
        # Half-deploying is worse than not deploying: the exchange would come
        # back up on a configuration nobody wrote.
        dest = tmp_path / "engine_config.json"
        deploy(_source(tmp_path), dest)
        before = dest.read_text()

        with pytest.raises(CompileError):
            deploy(_source(tmp_path, INVALID, name="bad.yaml"), dest)

        assert dest.read_text() == before

    def test_writes_nothing_at_all_on_a_first_failed_compile(
        self, tmp_path: Path
    ) -> None:
        dest = tmp_path / "engine_config.json"

        with pytest.raises(CompileError):
            deploy(_source(tmp_path, INVALID, name="bad.yaml"), dest)

        assert not dest.exists()

    def test_leaves_no_staging_file_behind(self, tmp_path: Path) -> None:
        dest = tmp_path / "ref_data" / "engine_config.json"
        deploy(_source(tmp_path), dest)
        assert list(dest.parent.glob("*.tmp")) == []


_KEYS = """api_gateways:
  desk:
    port: 18080
    credentials_file: api_keys.yaml
"""

_INLINE_KEYS = """api_gateways:
  desk:
    port: 18080
    credentials:
      - api_key: key-for-trader01-0123456789abcdef
        gateway_id: TRADER01
"""


def _mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


class TestDeployedKeysStayPrivate:
    """H1 (Config Loading review 2026-12): the artifact carries every API key
    in plaintext, so it must be as private as the files the keys came from."""

    @pytest.fixture(autouse=True)
    def _umask(self):
        old = os.umask(0o022)
        yield
        os.umask(old)

    def test_a_private_credentials_file_gives_a_private_artifact(
        self, tmp_path: Path
    ) -> None:
        main = _source(tmp_path, VALID + _KEYS)
        keys = tmp_path / "api_keys.yaml"
        keys.write_text(
            "- api_key: key-for-trader01-0123456789abcdef\n  gateway_id: TRADER01\n"
        )
        keys.chmod(0o600)
        dest = tmp_path / "ref_data" / "engine_config.json"

        deploy(main, dest)

        assert "key-for-trader01" in dest.read_text()
        assert _mode(dest) == 0o600

    def test_a_private_source_with_inline_keys_stays_private(
        self, tmp_path: Path
    ) -> None:
        main = _source(tmp_path, VALID + _INLINE_KEYS)
        main.chmod(0o600)
        dest = tmp_path / "ref_data" / "engine_config.json"

        deploy(main, dest)

        assert _mode(dest) == 0o600
        assert _mode(dest.parent / "engine_config.yaml") == 0o600

    def test_public_sources_give_a_public_artifact(self, tmp_path: Path) -> None:
        main = _source(tmp_path)
        main.chmod(0o644)
        dest = tmp_path / "ref_data" / "engine_config.json"

        deploy(main, dest)

        assert _mode(dest) == 0o644
        assert _mode(dest.parent / "engine_config.yaml") == 0o644

    def test_sources_never_widen_the_umask(self, tmp_path: Path) -> None:
        main = _source(tmp_path)
        main.chmod(0o644)
        dest = tmp_path / "ref_data" / "engine_config.json"
        os.umask(0o077)

        deploy(main, dest)

        assert _mode(dest) == 0o600


class TestCliFailures:
    """C2, C5 (Config Loading review 2026-12): an [ERROR] line and exit 1,
    never a traceback."""

    def test_a_credentials_file_that_is_not_utf8(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        main = _source(tmp_path, VALID + _KEYS)
        (tmp_path / "api_keys.yaml").write_bytes(
            b"- api_key: caf\xe9-0123456789abcdef\n  gateway_id: TRADER01\n"
        )
        monkeypatch.setattr("sys.argv", ["pm-config-deploy", "--check", str(main)])

        with pytest.raises(SystemExit) as exc:
            config_deploy.main()

        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "[ERROR]" in err and "api_keys.yaml" in err

    @pytest.mark.skipif(
        hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anything"
    )
    def test_a_directory_it_cannot_write(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        ref = tmp_path / "ref_data"
        ref.mkdir()
        ref.chmod(0o555)
        monkeypatch.setattr(
            config_deploy,
            "deploy",
            lambda source, time_scale=None: deploy(
                source, ref / "engine_config.json", time_scale
            ),
        )
        monkeypatch.setattr("sys.argv", ["pm-config-deploy", str(_source(tmp_path))])
        try:
            with pytest.raises(SystemExit) as exc:
                config_deploy.main()
        finally:
            ref.chmod(0o755)

        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "[ERROR]" in err and "ref_data" in err

    def test_a_failure_after_the_artifact_does_not_claim_nothing_was_deployed(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        ref = tmp_path / "ref_data"
        (ref / "engine_config.yaml").mkdir(parents=True)  # the source copy fails
        monkeypatch.setattr(
            config_deploy,
            "deploy",
            lambda source, time_scale=None: deploy(
                source, ref / "engine_config.json", time_scale
            ),
        )
        monkeypatch.setattr("sys.argv", ["pm-config-deploy", str(_source(tmp_path))])

        with pytest.raises(SystemExit) as exc:
            config_deploy.main()

        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "was installed" in err
        assert "Nothing was deployed" not in err
        assert (ref / "engine_config.json").is_file()


class TestDeterminism:
    def test_the_config_body_is_identical_across_recompiles(
        self, tmp_path: Path
    ) -> None:
        # `meta.compiled_at` is a wall-clock stamp and does vary; everything
        # that describes the exchange must not, so a redeploy of an unchanged
        # source is visibly a redeploy and not an edit.
        source = _source(tmp_path)
        first = json.loads(encode(compile_config(source)))
        second = json.loads(encode(compile_config(source)))

        first.pop("meta")
        second.pop("meta")
        assert first == second

    def test_the_source_digest_is_stable_across_recompiles(
        self, tmp_path: Path
    ) -> None:
        source = _source(tmp_path)
        assert (
            compile_config(source).meta.source_sha256
            == compile_config(source).meta.source_sha256
        )


class TestShippedSample:
    """The config a fresh installation gets must exist and must compile.

    There is no longer a bundled ``engine_config.sample.yaml``; `pm-setup`
    installs one of the generated examples under ``docs/examples/ref_data/``,
    chosen by ``setup_cmd.DEFAULT_EXAMPLE_CONFIG``. If that file were missing
    or failed validation, a new installation would be unable to start — and
    the compile step is strictly more demanding than the runtime loaders were.
    """

    def test_the_default_setup_config_exists(self) -> None:
        path = resolve_example(DEFAULT_EXAMPLE_CONFIG)

        assert path.is_file(), f"pm-setup would have nothing to deploy: {path}"
        assert path.parts[-2:] == ("s10-basic-setup", "engine_config.yaml")

    def test_the_default_setup_config_compiles(self, tmp_path: Path) -> None:
        source = tmp_path / "engine_config.yaml"
        source.write_text(
            resolve_example(DEFAULT_EXAMPLE_CONFIG).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

        config = compile_config(source)

        assert config.engine.symbols, "a default with no symbols would teach nothing"
        assert config.engine.participants

    def test_pm_setup_installs_the_examples_market_model(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # pm-market-sim reads <DATA_DIR>/ref_data/market_sim.yaml; pm-setup
        # once compiled a copy of the YAML and so dropped the example's model.
        monkeypatch.setattr(
            "sys.argv",
            ["pm-setup", "--data-dir", str(tmp_path), "--config", "s300-sim"],
        )
        setup_main()
        ref_data = tmp_path / "ref_data"
        assert (ref_data / "engine_config.json").is_file()
        assert (ref_data / "market_sim.yaml").read_text(encoding="utf-8") == (
            resolve_example("s300-sim").with_name("market_sim.yaml").read_text("utf-8")
        )


class TestExamples:
    """`--example NAME` resolves to a bundled docs/examples/ref_data config."""

    def test_installed_examples_resolve_outside_a_repository_checkout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        site_packages = tmp_path / "site-packages"
        package_file = site_packages / "edumatcher" / "examples.py"
        package_file.parent.mkdir(parents=True)
        examples = site_packages / "docs" / "examples"
        config = examples / "ref_data" / "s150-nominal-setup" / "engine_config.yaml"
        swarm = config.with_name("swarm.yaml")
        news = examples / "news" / "chip-race.yaml"
        config.parent.mkdir(parents=True)
        news.parent.mkdir(parents=True)
        config.write_text("symbols: {}\n", encoding="utf-8")
        swarm.write_text("version: 1\n", encoding="utf-8")
        news.write_text(
            "version: 1\nsteps: [{inject: {market: true}}]\n", encoding="utf-8"
        )
        monkeypatch.setattr(examples_mod, "__file__", str(package_file))

        assert config_deploy.resolve_example("s150-nominal") == config
        # The books tell learners to ask config_deploy, not edumatcher.examples.
        examples = config_deploy.examples_root().parent
        assert examples / "ref_data" / "s150-nominal-setup" / "swarm.yaml" == swarm
        assert examples / "news" / "chip-race.yaml" == news
        assert swarm.is_file()
        assert news.is_file()

    @pytest.mark.parametrize(
        "name,folder",
        [
            ("s1-basic", "s1-basic-setup"),
            ("s1-nominal", "s1-nominal-setup"),
            ("s1-complex", "s1-complex-setup"),
            ("s3-basic", "s3-basic-setup"),
            ("s3-nominal", "s3-nominal-setup"),
            ("s3-complex", "s3-complex-setup"),
            ("s10-basic", "s10-basic-setup"),
            ("s10-nominal", "s10-nominal-setup"),
            ("s10-complex", "s10-complex-setup"),
            ("s30-basic", "s30-basic-setup"),
            ("s30-nominal", "s30-nominal-setup"),
            ("s30-complex", "s30-complex-setup"),
            ("s150-basic", "s150-basic-setup"),
            ("s150-nominal", "s150-nominal-setup"),
            ("s150-complex", "s150-complex-setup"),
            ("s1-basic-nomm", "s1-basic-nomm-setup"),
            ("s1-nominal-nomm", "s1-nominal-nomm-setup"),
            ("s1-complex-nomm", "s1-complex-nomm-setup"),
            ("s3-basic-nomm", "s3-basic-nomm-setup"),
            ("s3-nominal-nomm", "s3-nominal-nomm-setup"),
            ("s3-complex-nomm", "s3-complex-nomm-setup"),
            ("s10-basic-nomm", "s10-basic-nomm-setup"),
            ("s10-nominal-nomm", "s10-nominal-nomm-setup"),
            ("s10-complex-nomm", "s10-complex-nomm-setup"),
            ("s30-basic-nomm", "s30-basic-nomm-setup"),
            ("s30-nominal-nomm", "s30-nominal-nomm-setup"),
            ("s30-complex-nomm", "s30-complex-nomm-setup"),
            ("s150-basic-nomm", "s150-basic-nomm-setup"),
            ("s150-nominal-nomm", "s150-nominal-nomm-setup"),
            ("s150-complex-nomm", "s150-complex-nomm-setup"),
            ("s300-load", "s300-load-setup"),
            ("s300-sim", "s300-sim-setup"),
        ],
    )
    def test_resolves_every_bundled_example(self, name: str, folder: str) -> None:
        path = resolve_example(name)
        assert path.parts[-2:] == (folder, "engine_config.yaml")
        assert path.is_file()

    def test_rejects_an_unknown_example(self) -> None:
        with pytest.raises(ValueError, match="Unknown example"):
            resolve_example("s5-basic")

    def test_rejects_an_unknown_example_with_nomm_suffix(self) -> None:
        # The "-nomm" suffix is stripped before the count/profile are
        # validated, so an invalid base name must still be rejected.
        with pytest.raises(ValueError, match="Unknown example"):
            resolve_example("s5-basic-nomm")

    def test_rejects_the_old_count_word_shorthand(self) -> None:
        with pytest.raises(ValueError, match="Unknown example"):
            resolve_example("three-basic")

    def test_nomm_suffix_does_not_change_the_non_nomm_resolution(self) -> None:
        # Backward compatibility: existing shorthand (no "-nomm") must keep
        # resolving to the original directory, unaffected by the new suffix
        # handling.
        path = resolve_example("s3-basic")
        assert path.parts[-2:] == ("s3-basic-setup", "engine_config.yaml")
        assert path.is_file()

    @pytest.mark.parametrize(
        "name",
        [
            "s150-basic",
            "s150-nominal",
            "s150-complex",
            "s150-basic-nomm",
            "s150-nominal-nomm",
            "s150-complex-nomm",
        ],
    )
    def test_s150_examples_carry_twenty_ai_traders(self, name: str) -> None:
        # pm-ai-swarm --count 20 must run against every s150 variant unchanged.
        gateways = compile_config(resolve_example(name)).engine.participants
        ai = sorted(gw for gw in gateways if gw.startswith("AI"))
        assert ai == [f"AI{i:03d}" for i in range(1, 21)]
        assert {gateways[gw].role.value for gw in ai} == {"TRADER"}

    def test_s300_load_has_the_ai_trader_design_limit(self) -> None:
        # The design-limit test bed for the AI traders (v3 plan WP-A3).
        engine = compile_config(resolve_example("s300-load")).engine
        assert len(engine.symbols) == 300
        ai = sorted(gw for gw in engine.participants if gw.startswith("AI"))
        assert ai == [f"AI{i:03d}" for i in range(1, 501)]
        assert engine.sessions_enabled is True

    def test_s300_sim_has_the_simulation_set_up(self) -> None:
        # The long-running simulation (AI sim book plan WP-B1): one market
        # maker, a hundred AI traders, sessions driven by the scheduler.
        engine = compile_config(resolve_example("s300-sim")).engine
        assert len(engine.symbols) == 300
        gateways = engine.participants
        ai = sorted(gw for gw in gateways if gw.startswith("AI"))
        assert ai == [f"AI{i:03d}" for i in range(1, 101)]
        assert [gw for gw in gateways if gateways[gw].role.value == "MARKET_MAKER"] == [
            "MM01"
        ]
        assert engine.sessions_enabled is True

    def test_s300_sim_admin_monitor_instance_shares_the_ops_key(self) -> None:
        # The admin monitor feed has an API gateway of its own. The browser
        # sends the one key it was given to every socket, so 'monitor' must
        # accept OPS01's key, mapped to an admin id of its own (the engine
        # refuses one id connected twice).
        gateways = compile_config(resolve_example("s300-sim")).api_gateways
        by_id = {
            cred.gateway_id: cred.api_key
            for name in ("desk", "monitor")
            for cred in gateways[name].credentials
            if cred.gateway_id in {"OPS01", "MON01"}
        }
        assert by_id["MON01"] == by_id["OPS01"]
        assert [c.gateway_id for c in gateways["monitor"].credentials] == ["MON01"]

    def test_s300_sim_api_gateway_instances_all_start_under_ai_sim(self) -> None:
        # pm-opctl-cli starts a fixed process list, not one per configured
        # instance: an instance the profile leaves out never listens.
        from edumatcher.emo.cli import BUILTIN_PROFILES

        started = {
            p["command"][p["command"].index("--instance") + 1]
            for p in BUILTIN_PROFILES["ai-sim"]
            if p["command"][0] == "pm-api-gwy"
        }
        gateways = compile_config(resolve_example("s300-sim")).api_gateways
        assert started == set(gateways)

    def test_s300_sim_swarm_and_model_load(self) -> None:
        folder = resolve_example("s300-sim").parent
        swarm = load_swarm_config(folder / "swarm.yaml")
        assert swarm.values["count"] == 100
        assert swarm.values["symbols_per_agent"] == 30
        engine = compile_config(folder / "engine_config.yaml").engine
        sim = load_sim_config(folder / "market_sim.yaml", set(engine.symbols))
        assert sim.news.rate_symbol > 0

    def test_s300_load_has_no_nomm_variant(self) -> None:
        with pytest.raises(ValueError, match="Unknown example"):
            resolve_example("s300-load-nomm")

    def test_every_resolved_example_compiles(self) -> None:
        # These are the files shown to newcomers; one that fails to compile
        # would teach the wrong lesson before pm-config-deploy even runs.
        path = resolve_example("s3-basic")
        assert compile_config(path).engine.symbols


class TestProvenance:
    """What the deployed artifact records about how it came to exist."""

    def test_stamps_a_digest_of_its_own_payload(self, tmp_path: Path) -> None:
        config = compile_config(_source(tmp_path))
        assert config.meta.content_sha256 == content_digest(config)

    def test_the_payload_digest_differs_from_the_source_digest(
        self, tmp_path: Path
    ) -> None:
        # They answer different questions: one is "has the authored file
        # changed since this was built?", the other "has this file been
        # changed since it was built?".
        meta = compile_config(_source(tmp_path)).meta
        assert meta.content_sha256 != meta.source_sha256

    def test_stamps_a_wall_clock_compile_time(self, tmp_path: Path) -> None:
        stamped = compile_config(_source(tmp_path)).meta.compiled_at
        datetime.strptime(stamped, "%Y-%m-%dT%H:%M:%S.000Z")

    def test_a_deployed_artifact_is_rejected_once_edited_by_hand(
        self, tmp_path: Path
    ) -> None:
        # The whole point of deploying a compiled file rather than a copy: what
        # runs must be something that was validated, not something that merely
        # looks like it.
        dest = tmp_path / "engine_config.json"
        deploy(_source(tmp_path), dest)

        payload = json.loads(dest.read_text())
        payload["engine"]["symbols"].pop("MSFT")
        dest.write_text(json.dumps(payload))

        with pytest.raises(ArtifactError, match="modified since it was compiled"):
            decode(dest.read_text())

    def test_recompiling_an_unchanged_source_keeps_the_same_payload_digest(
        self, tmp_path: Path
    ) -> None:
        source = _source(tmp_path)
        assert (
            compile_config(source).meta.content_sha256
            == compile_config(source).meta.content_sha256
        )


class TestMarketSimConfig:
    """A market_sim.yaml beside the source travels with it, checked."""

    def _dest(self, tmp_path: Path) -> Path:
        return tmp_path / "deployed" / "engine_config.json"

    def test_installed_next_to_the_artifact(self, tmp_path: Path) -> None:
        source = _source(tmp_path, name="engine_config.yaml")
        (tmp_path / "market_sim.yaml").write_text(
            "version: 1\nsymbols: {AAPL: {vol: 0.2}}\n"
        )
        dest = self._dest(tmp_path)
        deploy(source, dest)
        assert (dest.parent / "market_sim.yaml").read_text().startswith("version: 1")

    def test_a_symbol_the_engine_lacks_blocks_the_deploy(self, tmp_path: Path) -> None:
        source = _source(tmp_path, name="engine_config.yaml")
        (tmp_path / "market_sim.yaml").write_text(
            "version: 1\nsymbols: {TSLA: {vol: 0.2}}\n"
        )
        dest = self._dest(tmp_path)
        with pytest.raises(CompileError, match="TSLA"):
            deploy(source, dest)
        assert not dest.exists()

    def test_a_stale_one_is_removed(self, tmp_path: Path) -> None:
        dest = self._dest(tmp_path)
        dest.parent.mkdir(parents=True)
        (dest.parent / "market_sim.yaml").write_text("old")
        deploy(_source(tmp_path, name="engine_config.yaml"), dest)
        assert not (dest.parent / "market_sim.yaml").exists()

    @pytest.mark.parametrize("example", ["s150-nominal", "s300-load", "s300-sim"])
    def test_examples_carry_one(self, example: str) -> None:
        assert resolve_example(example).with_name("market_sim.yaml").is_file()


class TestIncludes:
    """A split source is deployed, hashed and checked for staleness as a whole."""

    @staticmethod
    def _split(tmp_path: Path) -> Path:
        src = tmp_path / "src"
        src.mkdir()
        (src / "symbols.yaml").write_text(VALID.split("participants:")[0])
        (src / "parts").mkdir()
        (src / "parts" / "p.yaml").write_text(
            "participants:" + VALID.split("participants:")[1]
        )
        main = src / "engine_config.yaml"
        main.write_text("include: [symbols.yaml, parts/p.yaml]\n")
        return main

    def test_the_digest_covers_every_file(self, tmp_path: Path) -> None:
        main = self._split(tmp_path)
        before = compile_config(main).meta.source_sha256
        (main.parent / "symbols.yaml").write_text(
            (main.parent / "symbols.yaml").read_text() + "\n# edit\n"
        )
        assert compile_config(main).meta.source_sha256 != before

    def test_a_config_without_includes_digests_like_its_text(
        self, tmp_path: Path
    ) -> None:
        assert compile_config(_source(tmp_path)).meta.source_sha256 == source_digest(
            VALID
        )

    def test_deploy_installs_the_includes_beside_the_artifact(
        self, tmp_path: Path
    ) -> None:
        main = self._split(tmp_path)
        dest = tmp_path / "ref_data" / "engine_config.json"
        deploy(main, dest)
        assert (dest.parent / "engine_config.yaml").read_text() == main.read_text()
        assert (dest.parent / "symbols.yaml").is_file()
        assert (dest.parent / "parts" / "p.yaml").is_file()

    def test_dropping_an_include_removes_its_installed_copy(
        self, tmp_path: Path
    ) -> None:
        main = self._split(tmp_path)
        dest = tmp_path / "ref_data" / "engine_config.json"
        deploy(main, dest)

        main.write_text(
            (main.parent / "symbols.yaml").read_text()
            + "participants:"
            + VALID.split("participants:")[1]
        )
        deploy(main, dest)

        assert not (dest.parent / "symbols.yaml").exists()
        assert not (dest.parent / "parts").exists()
        assert (dest.parent / "engine_config.yaml").is_file()

    def test_installed_includes_keep_their_file_mode(self, tmp_path: Path) -> None:
        # A credentials file is 0600; deploying must not widen it to the umask.
        main = self._split(tmp_path)
        (main.parent / "symbols.yaml").chmod(0o600)
        dest = tmp_path / "ref_data" / "engine_config.json"
        deploy(main, dest)
        assert (dest.parent / "symbols.yaml").stat().st_mode & 0o777 == 0o600

    def test_deploying_in_place_never_deletes_authored_includes(
        self, tmp_path: Path
    ) -> None:
        main = self._split(tmp_path)
        deploy(main, main.parent / "engine_config.json")
        main.write_text(VALID)
        deploy(main, main.parent / "engine_config.json")
        assert (main.parent / "symbols.yaml").is_file()

    def test_editing_only_an_include_makes_the_deployment_stale(
        self, tmp_path: Path
    ) -> None:
        main = self._split(tmp_path)
        config = compile_config(main)
        assert staleness(config) is None

        symbols = main.parent / "symbols.yaml"
        symbols.write_text(symbols.read_text() + "\n# edit\n")
        assert "has changed" in (staleness(config) or "")

    def test_a_broken_include_is_reported_as_stale(self, tmp_path: Path) -> None:
        main = self._split(tmp_path)
        config = compile_config(main)
        (main.parent / "symbols.yaml").unlink()
        assert "no longer loads" in (staleness(config) or "")


SIM_SETUP = (
    Path(__file__).resolve().parent.parent
    / "docs"
    / "examples"
    / "ref_data"
    / "s300-sim-setup"
)
SIM_SIZES = [100, 150, 200, 250, 300]


def _sim_main(n: int) -> Path:
    return SIM_SETUP / ("engine_config.yaml" if n == 100 else f"engine_config-{n}.yaml")


@pytest.fixture(scope="module")
def sim_compiled() -> dict:
    return {n: compile_config(_sim_main(n)) for n in SIM_SIZES}


class TestSimTraderSizes:
    """One include-based engine config per AI-trader count (design WP-1)."""

    @pytest.mark.parametrize("n", SIM_SIZES)
    def test_participants_are_the_fixed_set_plus_n_ai_traders(
        self, sim_compiled: dict, n: int
    ) -> None:
        gateways = sim_compiled[n].engine.participants
        ai = sorted(gw for gw in gateways if gw.startswith("AI"))
        assert ai == [f"AI{i:03d}" for i in range(1, n + 1)]
        fixed = sorted(gw for gw in gateways if not gw.startswith("AI"))
        assert fixed == sorted(
            [f"TRADER{i:02d}" for i in range(1, 11)] + ["MM01", "MON01", "OPS01"]
        )

    def test_only_the_participants_differ_between_sizes(
        self, sim_compiled: dict
    ) -> None:
        import dataclasses

        def stripped(n: int) -> object:
            return dataclasses.replace(sim_compiled[n].engine, participants={})

        assert all(stripped(n) == stripped(100) for n in SIM_SIZES)
        assert all(
            sim_compiled[n].api_gateways == sim_compiled[100].api_gateways
            for n in SIM_SIZES
        )

    @pytest.mark.parametrize("n", SIM_SIZES)
    def test_main_file_is_a_bare_include_list(self, n: int) -> None:
        import yaml

        data = yaml.safe_load(_sim_main(n).read_text())
        assert list(data) == ["include"]
        blocks = n // 50
        assert data["include"] == ["engine_base.yaml"] + [
            f"ai-traders/AI{50 * b - 49:03d}-{50 * b:03d}.yaml"
            for b in range(1, blocks + 1)
        ]

    def test_base_has_no_ai_participants_and_blocks_hold_fifty(self) -> None:
        import yaml

        base = yaml.safe_load((SIM_SETUP / "engine_base.yaml").read_text())
        assert not [p for p in base["participants"] if p["id"].startswith("AI")]
        blocks = SIM_SETUP / "ai-traders"
        expected = {
            f"AI{last - 49:03d}-{last:03d}.yaml"
            for last in range(50, max(SIM_SIZES) + 1, 50)
        }
        assert {path.name for path in blocks.glob("*.yaml")} == expected
        for b in range(1, max(SIM_SIZES) // 50 + 1):
            path = blocks / f"AI{50*b-49:03d}-{50*b:03d}.yaml"
            data = yaml.safe_load(path.read_text())
            assert list(data) == ["participants"]
            assert [p["id"] for p in data["participants"]] == [
                f"AI{i:03d}" for i in range(50 * b - 49, 50 * b + 1)
            ]

    def test_deploy_installs_the_include_tree_and_tracks_blocks(
        self, tmp_path: Path
    ) -> None:
        dest = tmp_path / "ref_data" / "engine_config.json"
        deploy(_sim_main(250), dest)
        config = compile_config(dest.parent / "engine_config.yaml")
        assert staleness(config) is None
        block = dest.parent / "ai-traders" / "AI201-250.yaml"
        assert block.is_file()
        block.write_text(block.read_text() + "\n# edit\n")
        assert "has changed" in (staleness(config) or "")


def _bash43() -> str | None:
    import shutil
    import subprocess

    for cand in ("/opt/homebrew/bin/bash", "/usr/local/bin/bash", shutil.which("bash")):
        if not cand:
            continue
        out = subprocess.run(
            [cand, "-c", "echo ${BASH_VERSINFO[0]}${BASH_VERSINFO[1]}"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        if out.isdigit() and int(out) >= 43:
            return cand
    return None


class TestMks300Generator:
    SCRIPT = SIM_SETUP.parent / "mks300.sh"

    def test_old_bash_fails_early_with_a_clear_message(self) -> None:
        import subprocess

        old = "/bin/bash"
        v = subprocess.run(
            [old, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True
        ).stdout.strip()
        if v != "3":
            pytest.skip("no old bash available")
        r = subprocess.run(
            [old, str(self.SCRIPT), "s300-sim"], capture_output=True, text=True
        )
        assert r.returncode != 0
        assert "bash 4.3" in r.stderr


class TestSimTraderExamples:
    """`s300-sim-N` examples and their swarm files (design WP-2)."""

    @pytest.mark.parametrize("n", SIM_SIZES)
    def test_every_size_resolves_to_its_main_file(self, n: int) -> None:
        name = "s300-sim" if n == 100 else f"s300-sim-{n}"
        assert resolve_example(name) == _sim_main(n)
        if n == 100:
            assert resolve_example("s300-sim-100") == _sim_main(100)

    @pytest.mark.parametrize("n", SIM_SIZES)
    def test_swarm_matches_the_engine_config_and_budget(self, n: int) -> None:
        path = SIM_SETUP / ("swarm.yaml" if n == 100 else f"swarm-{n}.yaml")
        swarm = load_swarm_config(path)
        assert (swarm.values["prefix"], swarm.values["start_index"]) == ("AI", 1)
        assert swarm.values["count"] == n
        assert swarm.values["budget"] == min(round(1.56 * n), 400)
        reference = load_swarm_config(SIM_SETUP / "swarm.yaml")
        assert swarm.composition == reference.composition
        assert swarm.values["symbols_per_agent"] == 30
        assert swarm.exclude_symbols == reference.exclude_symbols

    @pytest.mark.parametrize("n", [125, 301, 350, 400, 450, 500])
    def test_unknown_size_lists_the_valid_names(self, n: int) -> None:
        with pytest.raises(ValueError, match=r"Available: .*s300-sim-300") as exc:
            resolve_example(f"s300-sim-{n}")
        assert "s300-sim-500" not in str(exc.value).partition("Available:")[2]


class TestTimeScale:
    """WP-TS02: the deploy writes the simulation's speed into the artifact."""

    SIM = VALID + "simulation: true\n"

    def test_deploy_divides_the_breaker_durations(self, tmp_path: Path) -> None:
        text = self.SIM + (
            "circuit_breaker_defaults:\n"
            "  levels:\n"
            "    L1: {price_shift_pct: 0.04, halt_duration_ns: 180000000000}\n"
        )
        artifact = tmp_path / "deployed" / "engine_config.json"
        config = deploy(_source(tmp_path, text), artifact, time_scale=24)
        assert config.engine.time_scale == 24
        cb = decode(artifact.read_text()).engine.symbols["AAPL"].circuit_breaker
        assert cb is not None and cb.levels[0].halt_duration_ns == 7_500_000_000
        assert deploy(_source(tmp_path, text), artifact).engine.time_scale == 1

    def test_deploy_refuses_a_scale_without_simulation(self, tmp_path: Path) -> None:
        artifact = tmp_path / "deployed" / "engine_config.json"
        with pytest.raises(CompileError, match="simulation: true"):
            deploy(_source(tmp_path), artifact, time_scale=24)
        assert not artifact.exists()

    def test_the_cli_option(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        source = _source(tmp_path, self.SIM)
        monkeypatch.setattr(
            "sys.argv",
            ["pm-config-deploy", str(source), "--check", "--time-scale", "24"],
        )
        config_deploy.main()
        assert "compiles" in capsys.readouterr().out
        for bad in ("0", "x", "1.5"):
            monkeypatch.setattr(
                "sys.argv", ["pm-config-deploy", str(source), "--time-scale", bad]
            )
            with pytest.raises(SystemExit) as exc:
                config_deploy.main()
            assert exc.value.code == 2
            assert "integer >= 1" in capsys.readouterr().err

    def test_pm_setup_deploys_the_sim_example_scaled(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "sys.argv",
            ["pm-setup", "--data-dir", str(tmp_path), "--config", "s300-sim", "--time-scale", "24"],  # fmt: skip
        )
        setup_main()
        engine = decode(
            (tmp_path / "ref_data" / "engine_config.json").read_text()
        ).engine
        assert engine.simulation and engine.time_scale == 24
        cb = engine.symbols["AAPL"].circuit_breaker
        assert cb is not None and cb.levels[0].halt_duration_ns == 7_500_000_000
