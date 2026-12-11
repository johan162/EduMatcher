#!/bin/bash
# Build Script
# Description: Automates testing, static analysis, formatting checks, and package building.
# CI/CD Support: Yes. Can be run in CI environments.
# Usage: ./scripts/mkbld.sh [--dry-run] [--help] [--no-cov]
#
# Example: ./scripts/mkbld.sh
# Example: ./scripts/mkbld.sh --dry-run
# Example: ./scripts/mkbld.sh --help
# Example: ./scripts/mkbld.sh --intro  # Also builds the Exchange Intro PDF bundle (skipped by default)

set -euo pipefail # Exit on any error or uninitialized variable

# =====================================
# CONFIGURATION
# =====================================

declare GITHUB_USER="johan162"
declare SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
declare PROGRAMNAME="edumatcher"
declare PROGRAMNAME_PRETTY="EduMatcher"
declare COVERAGE="90"

# Detect CI environment
if [ -n "${CI:-}" ] || [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "🔧 Running in CI mode"
    CI_MODE=true
else
    echo "🔧 Running in local mode"
    CI_MODE=false
fi

# Color codes (disabled in CI)
if [ "$CI_MODE" = true ]; then
    GREEN=""
    RED=""
    YELLOW=""
    BLUE=""
    NC=""
else
    GREEN='\033[0;32m'
    RED='\033[0;31m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    NC='\033[0m'
fi

# Default options
DRY_RUN=false
HELP=false
BUILD_INTRO=false
NO_COV=false
NO_DOCS=false
NO_NPM=false

# Determine available number of CPU cores for parallel execution
# For both Linux and macOS
NUM_CORES=$(nproc --all 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 1)

# The documentation build (Phase 5) is started in the background once pytest reports
# 99% progress, since the tail of the test run is sequential and leaves most cores idle.
# DOCS_START_DELAY is the number of seconds to wait after that before the docs build
# actually starts. Tune it to the build machine (override from environment).
DOCS_START_DELAY="${DOCS_START_DELAY:-3}"
DOCS_PID=""
DOCS_LOG=""
PYTEST_LOG=""
PYTEST_DONE=""

# Kill the background docs build if the script exits early (e.g. pytest failure)
cleanup_docs() {
    if [ -n "$DOCS_PID" ]; then
        pkill -P "$DOCS_PID" 2>/dev/null || true
        kill "$DOCS_PID" 2>/dev/null || true
    fi
}
trap cleanup_docs EXIT

# =====================================
# Functions to print colored output
# =====================================
print_step() {
    echo -e "${BLUE}==>${NC} ${1}"
}

print_step_colored() {
    echo -e "${BLUE}==> ${1}${NC}"
}

print_sub_step() {
    echo -e "${BLUE}  ->${1}${NC}"
}

print_success() {
    echo -e "${GREEN}✓ Success: ${1}${NC}"
}

print_success_colored() {
    if [ "$CI_MODE" = true ]; then
        echo -e "✓ Success: ${1}"
    else
        echo -e "${GREEN}✅ Success: ${1}${NC}"
    fi
}

print_error() {
    echo -e "${RED}✗ Error: ${NC} ${1}" >&2
}

print_error_colored() {
    if [ "$CI_MODE" = true ]; then
        echo -e "✗ Error: ${1}"
    else
        echo -e "${RED}❌ Error: ${1}${NC}"
    fi
}

print_warning() {
    echo -e "${YELLOW}⚠ Warning:${NC} ${1}"
}

print_warning_colored() {
    if [ "$CI_MODE" = true ]; then
        echo -e "⚠ Warning: ${1}"
    else
        echo -e "${YELLOW}⚠️  Warning: ${1}${NC}"
    fi
}

print_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

print_info_colored() {
    if [ "$CI_MODE" = true ]; then
        echo -e "ℹ $1"
    else
        echo -e "${BLUE}ℹ️  ${1}${NC}"
    fi
}

# Function to execute command or print it in dry-run mode
run_command() {
    local cmd="$1"
    local description="$2"
    
    if [ "$DRY_RUN" = true ]; then
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute: ${cmd}"
    else
        print_sub_step "$description"
        echo "Executing: $cmd"
        if eval "$cmd"; then
            print_success_colored "$description completed"
        else
            print_error_colored "$description failed"
            exit 1
        fi
    fi
}

# Function to execute two commands in parallel when both are required
run_parallel_commands2() {
    local cmd1="$1"
    local description1="$2"
    local cmd2="$3"
    local description2="$4"

    if [ "$DRY_RUN" = true ]; then
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute in parallel: ${cmd1}"
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute in parallel: ${cmd2}"
        return 0
    fi

    print_sub_step "Running two commands in parallel"
    echo -e "${YELLOW}  ->Executing (background): $cmd1${NC}"
    eval "$cmd1" &
    local pid1=$!

    echo -e "${YELLOW}  ->Executing (background): $cmd2${NC}"
    eval "$cmd2" &
    local pid2=$!

    local status1=0
    local status2=0

    wait "$pid1" || status1=$?
    wait "$pid2" || status2=$?

    if [ "$status1" -eq 0 ]; then
        print_success_colored "$description1 completed"
    else
        print_error_colored "$description1 failed"
    fi

    if [ "$status2" -eq 0 ]; then
        print_success_colored "$description2 completed"
    else
        print_error_colored "$description2 failed"
    fi

    if [ "$status1" -ne 0 ] || [ "$status2" -ne 0 ]; then
        exit 1
    fi
}

# Function to execute three commands in parallel when all are required
run_parallel_commands3() {
    local cmd1="$1"
    local description1="$2"
    local cmd2="$3"
    local description2="$4"
    local cmd3="$5"
    local description3="$6"

    if [ "$DRY_RUN" = true ]; then
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute in parallel: ${cmd1}"
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute in parallel: ${cmd2}"
        echo -e "${YELLOW}[DRY-RUN]${NC} Would execute in parallel: ${cmd3}"
        return 0
    fi

    print_sub_step "Running three commands in parallel"
    echo -e "${YELLOW}  ->Executing (background): $cmd1${NC}"
    eval "$cmd1" &
    local pid1=$!

    echo -e "${YELLOW}  ->Executing (background): $cmd2${NC}"
    eval "$cmd2" &
    local pid2=$!

    echo -e "${YELLOW}  ->Executing (background): $cmd3${NC}"
    eval "$cmd3" &
    local pid3=$!

    local status1=0
    local status2=0
    local status3=0

    wait "$pid1" || status1=$?
    wait "$pid2" || status2=$?
    wait "$pid3" || status3=$?

    if [ "$status1" -eq 0 ]; then
        print_success_colored "$description1 completed"
    else
        print_error_colored "$description1 failed"
    fi

    if [ "$status2" -eq 0 ]; then
        print_success_colored "$description2 completed"
    else
        print_error_colored "$description2 failed"
    fi

    if [ "$status3" -eq 0 ]; then
        print_success_colored "$description3 completed"
    else
        print_error_colored "$description3 failed"
    fi

    if [ "$status1" -ne 0 ] || [ "$status2" -ne 0 ] || [ "$status3" -ne 0 ]; then
        exit 1
    fi
}


# Build all documentation (Phase 5). Runs in a background subshell alongside the tail
# of pytest, see DOCS_START_DELAY above.
build_docs() {
    BUILD_EXCHANGE_INTRO_PDF=false
    BUILD_EXCHANGE_INTRO_EPUB=false
    if [ "$BUILD_INTRO" = true ]; then
        if [ -d "docs-exchange-intro" ]; then
            if [ -f "docs-exchange-intro/version.toml" ]; then
                EXCHANGE_INTRO_VERSION=$(awk -F'=' '/version/ { gsub(/[ "]/, "", $2); print $2; exit }' docs-exchange-intro/version.toml)
                print_sub_step "Detected Exchange Intro version: ${EXCHANGE_INTRO_VERSION}"
                BUILD_EXCHANGE_INTRO_PDF=true
                BUILD_EXCHANGE_INTRO_EPUB=true
            else
                print_warning "docs-exchange-intro/version.toml not found; skipping Exchange Intro PDF build"
                EXCHANGE_INTRO_VERSION="unknown"
                exit 1;
            fi
        else
            print_warning "docs-exchange-intro directory not found; skipping Exchange Intro PDF build"
        fi
    else
        print_info_colored "Skipping Exchange Intro PDF build (use --intro to enable)"
    fi

    # Step 5.2: Build User Guide PDF bundle 
    BUILD_USER_GUIDE_PDF=false
    if [ -d "docs" ]; then
        print_sub_step "Generating PDF version of User Guide for release assets..."
        BUILD_USER_GUIDE_PDF=true
    else
        print_warning "docs directory not found; skipping User Guide PDF build"
    fi

    # Clean up any previous PDF artifacts
    if [ "$BUILD_EXCHANGE_INTRO_PDF" = true ] && [ "$BUILD_USER_GUIDE_PDF" = true ]; then
        
        run_command "make -C docs-exchange-intro clean" "Cleaning previous PDF artifacts"
        print_sub_step "Building Exchange Intro Booklet"
        run_command "make -C docs-exchange-intro -j${NUM_CORES} all" "Building Exchange Intro Booklet" 

        run_command "make -C docs clean" "Cleaning previous PDF artifacts"
        print_sub_step "Building User Guide Omnibus"
        run_command "make -C docs -j${NUM_CORES} covers" "Building Books Covers" 
        run_command "make -C docs -j${NUM_CORES} omnibus" "Building Books" 

    else
        if [ "$BUILD_EXCHANGE_INTRO_PDF" = true ]; then
            print_sub_step "Building Exchange Intro Booklet"
            run_command "make -C docs-exchange-intro -j${NUM_CORES} all" "Building Exchange Intro Booklet" 

        fi

        if [ "$BUILD_USER_GUIDE_PDF" = true ]; then
            print_sub_step "Building User Guide Omnibus"
            run_command "make -C docs -j${NUM_CORES} covers" "Building Books Covers" 
            run_command "make -C docs -j${NUM_CORES} omnibus" "Building Books" 
        fi
    fi

    # The miquiz handbook: release assets of the GitHub release (mkghrelease.sh
    # attaches the PDF zip and the EPUB). miquiz is its own Poetry project and
    # builds with its own venv: poetry install --with docs in miquiz/.
    if [ -d "miquiz" ]; then
        print_sub_step "Building the miquiz handbook (PDF bundle and EPUB)"
        run_command "make -C miquiz -j${NUM_CORES} docs-bundle docs-epub" "Building the miquiz handbook"
    fi

    # Step 5.3: Build HTML docs site/
    print_sub_step "Generating HTML version of User Guide for site/ ..."
    run_command "make -C docs -j${NUM_CORES} docs" "Building HTML docs with Makefile"

    # Step 5.4: Bump the multipass bootstrap script version in the docs to match the current project version
    print_sub_step "Bumping multipass bootstrap script version in docs to match project version ${VERSION}"
    run_command "make -C docs mp-bump" "Bumping multipass bootstrap script version in docs"
}

# Help function
show_help() {
    cat << EOF
🚀 ${PROGRAMNAME_PRETTY} Build Script

DESCRIPTION:
    This script automates the build and validation process for the ${PROGRAMNAME_PRETTY} project.
    It runs tests, performs static analysis, checks code formatting, builds the package,
    and validates the built package.
    
    This script performs a complete build and validation process:
    1. Runs pytest with coverage reporting by default
    2. Performs static analysis with flake8 and mypy
    3. Checks code formatting with black
    4. Builds the Python package
    5. Validates the built package with twine 

USAGE: 
    $0 [OPTIONS]

OPTIONS:
    --dry-run       Print commands that would be executed without running them
    --help          Show this help message and exit
    --intro         Also build the Exchange Intro PDF bundle (skipped by default)
    --no-cov        Run pytest without coverage reporting or a coverage threshold
    --no-docs       Skip all documentation builds (PDF and HTML)

REQUIREMENTS:
    - Poetry must be installed and available on PATH
    - Development dependencies must be installed: poetry install --with dev
    - Must be run from the project root directory

EXAMPLES:
    $0                  # Run full build process
    $0 --dry-run        # Show what would be executed
    $0 --help           # Show this help

EXIT CODES:
    0    Success
    1    Build failure (tests, linting, or package build failed)
    2    Usage error
EOF
}

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        --help)
            HELP=true
            shift
            ;;
        --intro)
            BUILD_INTRO=true
            shift
            ;;
        --no-cov)
            NO_COV=true
            shift
            ;;
        --no-docs)
            NO_DOCS=true
            shift
            ;;
        --no-npm)
            NO_NPM=true
            shift
            ;;
        *)
            echo "Unknown option: $1" >&2
            echo "Use --help for usage information" >&2
            exit 2
            ;;
    esac
done

# Show help if requested
if [ "$HELP" = true ]; then
    show_help
    exit 0
fi



echo "=========================================="
echo "  ${PROGRAMNAME_PRETTY} Build Script"
echo "=========================================="
echo "Branch: $(git branch --show-current)"
echo "Commit: $(git rev-parse --short HEAD)"
if [ "$DRY_RUN" = true ]; then
    print_warning ""
    print_warning_colored "DRY-RUN MODE: Commands will be printed but not executed!"
    print_warning ""
fi
if [ "$NO_DOCS" = true ]; then
    print_warning_colored "NO-DOCS MODE: All documentation builds will be skipped."
fi
echo ""

# =====================================
# PHASE 1: PRE-BUILD VALIDATION
# =====================================

print_step_colored ""
print_step_colored "🔍 PHASE 1: PRE-BUILD VALIDATION"
print_step_colored ""

# 1.1 Check if we're in the root directory (pyproject.toml must exist)
run_command "test -f pyproject.toml" "Build script must be run from project root."

# Check if Poetry and required dev dependencies are available
if [ "$DRY_RUN" = false ]; then
    if ! command -v poetry &> /dev/null; then
        print_error "Poetry not found. Please install Poetry and try again."
        exit 2
    fi

    if ! poetry env info --path >/dev/null 2>&1; then
        print_error "Poetry environment not found. Please run: poetry install --with dev"
        exit 2
    fi

    POETRY_ENV_PATH="$(poetry env info --path)"
    print_sub_step "Using Poetry environment: ${POETRY_ENV_PATH}"

    for required_command in pytest flake8 mypy black twine; do
        if ! poetry run "$required_command" --version >/dev/null 2>&1; then
            print_error "Required Poetry command '$required_command' not found. Please run: poetry install --with dev"
            exit 2
        fi
    done
else
    print_sub_step "Would verify Poetry environment and required dev tools"
fi

# 1.3 Clean previous build and coverage artifacts
run_command "rm -rf dist/ build/ src/*.egg-info/ htmlcov/ docs/dist/*" "Cleaning previous build and coverage artifacts"

# 1.4 Get VERSION from pyproject.toml
VERSION="$(poetry version --short)"
print_sub_step "Detected version: ${VERSION}"
run_command "sed -i.bak -E 's/^  version *= *\{.*\}/  version = {'\"$VERSION\"'}/' README.md" "Updating version in README.md"

# Write the version shown in each GUI's top bar (src/version.json is committed so dev/CI work without a build)
for app in trader terminal log config book dash clearing audit; do
    run_command "printf '{ \"version\": \"%s\" }\n' \"$VERSION\" > web-apps/${app}-gui/apps/web/src/version.json" "Writing version.json for ${app} GUI"
done



# =======================================
# PHASE 2: STATIC ANALYSIS AND FORMATTING
# =======================================

echo ""
print_step_colored ""
print_step_colored "🧪 PHASE 2: STATIC ANALYSIS WITH FLAKE8, MYPY, AND BLACK"
print_step_colored ""

# Step 2.1: Generate shell completions, messages and schema documentation
print_sub_step "Generating shell completions, messages and schema documentation"
# run_command "make completion" "Generating shell completion scripts"
# run_command "make msgen" "Update generated messages and documentation"
# run_command "make dbdocs" "Update generated SQLite schema documentation"

run_parallel_commands3 "make completion" "Generating shell completion scripts" \
"make msgen" "Update generated messages and documentation" \
"make dbdocs" "Update generated SQLite schema documentation"

# Step 2.2: Run static analysis and formatting checks
print_sub_step "Running static analysis and formatting checks"
run_command "make check" "Running static analysis and formatting checks with Makefile"


# =====================================
# PHASE 3: RUN TESTS WITH COVERAGE
# =====================================

echo ""
print_step_colored ""
if [ "$NO_COV" = true ]; then
    print_step_colored "🧪 PHASE 3: CHECKING UNIT TESTS (NO COVERAGE)"
    PYTEST_COV="--no-cov"
    PYTEST_DESCRIPTION="Running tests without coverage"
else
    print_step_colored "🧪 PHASE 3: CHECKING UNIT TESTS & COVERAGE"
    PYTEST_COV="--cov-fail-under=${COVERAGE}"
    PYTEST_DESCRIPTION="Running tests with coverage"
fi
print_step_colored ""

previous_coverage_checksum=""
if [ "$NO_COV" = false ] && [ "$DRY_RUN" = false ] && [ -f "coverage.xml" ]; then
    previous_coverage_checksum="$(shasum -a 256 coverage.xml | awk '{print $1}')"
    print_sub_step "Recorded existing coverage.xml checksum"
fi

# Build the quiet flag for CI
if [ "$CI_MODE" = true ]; then
    PYTEST_QUIET="-q"
else
    PYTEST_QUIET=""
fi


# Step 3.05: Re-deploy the config file to ensure the latest settings are applied
if [ -f "src/data/ref_data/engine_config.yaml" ]; then
    run_command "poetry run pm-config-deploy src/data/ref_data/engine_config.yaml" "Re-deploying config file"
else
    print_warning "Engine config file not found. Deploying 's3-basic'"
    run_command "poetry run pm-config-deploy --example s3-basic" "Deploying 's3-basic' example config"
fi


if [ "$NO_NPM" = false ]; then
    print_sub_step "Running npm tests for web applications"
    # Step 3.1: Run npm verification and tests for up to three web applications at a time
    if [ -d "web-apps" ]; then
        pending_command=""
        pending_description=""
        pending_command2=""
        pending_description2=""
        for app_dir in web-apps/*; do
            if [ -d "$app_dir" ]; then
                printf -v app_command '(cd %q && npm install && npm run typecheck && npm run lint && npm test)' "$app_dir"
                app_description="npm verification and tests for $app_dir"
                if [ -z "$pending_command" ]; then
                    pending_command="$app_command"
                    pending_description="$app_description"
                elif [ -z "$pending_command2" ]; then
                    pending_command2="$app_command"
                    pending_description2="$app_description"
                else
                    run_parallel_commands3 "$pending_command" "$pending_description" \
                        "$pending_command2" "$pending_description2" "$app_command" "$app_description"
                    pending_command=""
                    pending_command2=""
                fi
            fi
        done
        if [ -n "$pending_command2" ]; then
            run_parallel_commands2 "$pending_command" "$pending_description" "$pending_command2" "$pending_description2"
        elif [ -n "$pending_command" ]; then
            run_command "$pending_command" "$pending_description"
        fi
    else
        print_warning "web-apps directory not found; skipping npm tests for web applications"
    fi
fi

# Start a watcher that launches the documentation build when pytest reaches 99%
# (or when pytest has finished, if it never printed 99%/100%)
if [ "$NO_DOCS" = false ] && [ "$DRY_RUN" = false ]; then
    DOCS_LOG="$(mktemp)"
    PYTEST_LOG="$(mktemp)"
    PYTEST_DONE="$(mktemp -u)"
    print_sub_step "Documentation build starts ${DOCS_START_DELAY}s after pytest reaches 99% (log: ${DOCS_LOG})"
    (
        until grep -qE '\[ *(99|100)%\]' "$PYTEST_LOG" || [ -e "$PYTEST_DONE" ]; do sleep 1; done
        sleep "$DOCS_START_DELAY"
        build_docs
    ) > "$DOCS_LOG" 2>&1 &
    DOCS_PID=$!
    # Pipe through tee so the watcher can see progress; stdout is no longer a tty so force colors
    PYTEST_TEE=" 2>&1 | tee ${PYTEST_LOG}"
    [ "$CI_MODE" = true ] || PYTEST_TEE=" --color=yes${PYTEST_TEE}"
else
    PYTEST_TEE=""
fi

# Step 3.2: Run pytest
run_command "poetry run pytest -n logical tests/ ${PYTEST_QUIET} ${PYTEST_COV}${PYTEST_TEE}" "$PYTEST_DESCRIPTION"
[ -z "$PYTEST_DONE" ] || touch "$PYTEST_DONE"

# Step 3.3: Update coverage badge in README
if [ "$NO_COV" = false ] && [ "$CI_MODE" = false ] && [ "$DRY_RUN" = false ]; then
    current_coverage_checksum=""
    if [ -f "coverage.xml" ]; then
        current_coverage_checksum="$(shasum -a 256 coverage.xml | awk '{print $1}')"
    fi

    if [ ! -f "coverage.xml" ]; then
        print_warning "coverage.xml not found after tests; skipping coverage badge update"
    elif [ "$current_coverage_checksum" = "$previous_coverage_checksum" ]; then
        print_info_colored "coverage.xml unchanged; skipping coverage badge update"
    else
        print_sub_step "Updating coverage badge in README.md"
        if [ -f "scripts/mkcovupd.sh" ]; then
            ./scripts/mkcovupd.sh
        else
            print_warning "Coverage badge update script not found"
        fi
    fi
elif [ "$NO_COV" = false ] && [ "$CI_MODE" = false ] && [ "$DRY_RUN" = true ]; then
    print_sub_step "Would compare coverage.xml checksum before updating README badge"
fi


# =======================================
# PHASE 4: BUILD AND VALIDATE PACKAGE
# =======================================

echo ""
print_step_colored ""
print_step_colored "📦 PHASE 4: PACKAGE BUILD & VALIDATION"
print_step_colored ""

# Step 4.1: Clean previous builds
run_command "rm -rf dist/ build/ src/*.egg-info/" "Cleaning previous builds"

# Step 4.2: Build package
run_command "poetry build" "Building package"

# Step 4.3: Check package with twine
run_command "poetry run twine check dist/*" "Validating package with twine"


# =======================================
# PHASE 5: BUILD DOCUMENTATION
# =======================================

echo ""
print_step_colored ""
print_step_colored "📦 PHASE 5: BUILD DOCUMENTATION"
print_step_colored ""

if [ "$NO_DOCS" = true ]; then
    print_info_colored "Skipping all documentation builds (--no-docs)"
elif [ "$DRY_RUN" = true ]; then
    build_docs
elif [ -n "$DOCS_PID" ]; then
    print_sub_step "Waiting for documentation build started in parallel with pytest"
    docs_status=0
    wait "$DOCS_PID" || docs_status=$?
    DOCS_PID=""
    cat "$DOCS_LOG"
    rm -f "$DOCS_LOG" "$PYTEST_LOG" "$PYTEST_DONE"
    if [ "$docs_status" -ne 0 ]; then
        print_error_colored "Documentation build failed"
        exit 1
    fi
fi


# =======================================
# PHASE 6: BUILD SUMMARY
# =======================================

if [ "$DRY_RUN" = false ]; then
    LAST_COMMIT_SHORT=$(git rev-parse --short HEAD)
    TIMESTAMP=$(git log -1 --format=%ct)
    LAST_COMMIT_DATE_TIME=$(TZ=UTC git log -1 --format=%cd --date=format-local:'%Y-%m-%d %H:%M:%S UTC')
    LAST_COMMIT_BRANCH_NAME=$(git rev-parse --abbrev-ref HEAD)
    echo ""
    print_step_colored "=========================================="
    print_success_colored "BUILD COMPLETED SUCCESSFULLY!"
    print_step_colored "=========================================="
    echo ""
    echo "📊 Build Summary:"
    echo "     Last commit: ${LAST_COMMIT_SHORT} on ${LAST_COMMIT_BRANCH_NAME}"
    echo "     Date:        ${LAST_COMMIT_DATE_TIME}"
    echo "     Build date:  $(date -u +"%Y-%m-%d %H:%M:%S UTC")"
    echo ""
    echo "📦 Artifacts:"
    if [ -d "dist" ] && [ "$(ls -A dist)" ]; then
        for file in dist/* docs/dist/*; do
            if [ -f "$file" ]; then
                FILENAME=$(basename "$file")
                SIZE=$(ls -lh "$file" | awk '{print $5}')
                echo -e "     - ${FILENAME}: ${BLUE}${SIZE}${NC}"
            fi
        done
    else
        print_warning "No artifacts found in 'dist/'!"
    fi
    if [ "$NO_COV" = false ]; then
        echo ""
        echo "📊 Coverage report:"
        echo "     - [htmlcov/index.html](htmlcov/index.html)"
    fi
else
    echo ""
    print_warning_colored "DRY-RUN completed. No commands were executed."
fi

echo ""
exit 0
# End of script
