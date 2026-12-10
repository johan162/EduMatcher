# Vendored third-party files

miquiz runs on a classroom LAN without internet access, so every asset it
serves is a file in this repository. Nothing is loaded from a CDN (a test
checks that no template or static file names an external URL).

## htmx

| | |
|---|---|
| Library | htmx (https://htmx.org) |
| Version | **2.0.11** |
| Licence | 0BSD (Zero-Clause BSD), copy in `src/miquiz/static/js/htmx.LICENSE.txt` |
| File | `src/miquiz/static/js/htmx.min.js` (`dist/htmx.min.js` of the package) |
| SHA-256 of the file | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| Source | npm registry tarball <https://registry.npmjs.org/htmx.org/-/htmx.org-2.0.11.tgz> |
| Tarball integrity | `sha512-Thx/WtpeOQqSrqBCw/A1cwGJGg4UrVa3+sW0GmrM3p4gJgO89ecH4qtbnyzDDWFvBTqjnIMCgELTNt636dtamA==` (as published by the registry) |

The file is byte-identical to the copy on jsDelivr
(`https://cdn.jsdelivr.net/npm/htmx.org@2.0.11/dist/htmx.min.js`),
checked when it was vendored. htmx is configured for miquiz's CSP in
`templates/base.html` (design §5.4): no `eval`, no script tags in
responses, same-origin requests only, no history cache, no injected styles.

### Updating

1. `npm view htmx.org version dist.tarball dist.integrity`.
2. Download the tarball, check it against `dist.integrity`, and take
   `package/dist/htmx.min.js` and `package/LICENSE` from it.
3. Replace the two files, then update the version and the SHA-256 above
   (`shasum -a 256 src/miquiz/static/js/htmx.min.js`). A test fails if the
   hash or the version recorded here does not match the file.
4. Run `make test` and `make container-test`, and look at a page that uses
   htmx (the Display menu) in a browser.

## Fonts

None. The pages use the system font stack. Inter was an option in the design
and is not shipped: it adds a font licence and about 300 KB for little
gain on a classroom LAN.
