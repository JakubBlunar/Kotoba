<#
.SYNOPSIS
    Cuts a release: bumps the version, tags it, and pushes so GitHub builds it.

.DESCRIPTION
    The version lives in three places that must agree — the Python package, the
    extension manifest, and the git tag — and the release workflow refuses to
    publish when they do not. Doing it by hand means remembering all three plus
    the right order of commits, tags and pushes, which is exactly the sort of
    thing that goes wrong at eleven at night.

    Everything that could make the release fail is checked before anything is
    changed, so a rejected run leaves the working tree exactly as it was.

.EXAMPLE
    .\release.ps1 -v 1.0.1

.EXAMPLE
    .\release.ps1 -v 1.1.0 -DryRun
    Says what it would do and stops without touching anything.
#>

param(
    [Parameter(Mandatory = $true, Position = 0)]
    [Alias('v')]
    [string] $Version,

    # For when the suites have just been run and the wait is not worth it.
    [switch] $SkipTests,

    # Poll GitHub until the release build finishes.
    [switch] $Watch,

    [switch] $DryRun
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$InitFile = "service/subtrans/__init__.py"
$ManifestFile = "extension/manifest.json"
$ActionsUrl = "https://github.com/JakubBlunar/Kotoba/actions"

function Step($message) { Write-Host "`n$message" -ForegroundColor Cyan }
function Note($message) { Write-Host "  $message" -ForegroundColor DarkGray }
function Good($message) { Write-Host "  $message" -ForegroundColor Green }

function Fail($message) {
    Write-Host "`nStopped: $message`n" -ForegroundColor Red
    exit 1
}

# Named so it cannot shadow git.exe and call itself forever.
function Invoke-Git {
    $output = & git @args 2>&1
    if ($LASTEXITCODE -ne 0) {
        Fail ("git " + ($args -join " ") + " failed:`n$output")
    }
    return $output
}

function Read-Text($path) {
    return [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot $path))
}

function Write-Text($path, $text) {
    # WriteAllText gives UTF-8 without a BOM; Set-Content on Windows PowerShell
    # would add one and show up as a spurious change in the diff.
    [System.IO.File]::WriteAllText((Join-Path $PSScriptRoot $path), $text)
}

# ---------------------------------------------------------------- the version

$Version = $Version.TrimStart('v', 'V')

# Anything with a suffix is deliberately refused: subtrans.updates ignores tags
# it cannot parse, so a "1.1.0-rc1" release would never be offered to anybody.
if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    Fail "'$Version' is not a plain version. Use three numbers, such as 1.0.1."
}

$tag = "v$Version"

$initText = Read-Text $InitFile
if ($initText -notmatch '__version__ = "([\d.]+)"') {
    Fail "Cannot find __version__ in $InitFile."
}
$current = $Matches[1]

if ([version] $Version -le [version] $current) {
    Fail "$Version is not newer than the current $current."
}

$manifestText = Read-Text $ManifestFile
$manifestVersions = ([regex] '"version":\s*"[\d.]+"').Matches($manifestText)
if ($manifestVersions.Count -ne 1) {
    Fail "Expected exactly one version in $ManifestFile, found $($manifestVersions.Count)."
}

Step "Releasing $current -> $Version"

# ------------------------------------------------------------- before we start

Step "Checking the repository"

$branch = (Invoke-Git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") {
    Fail "On branch '$branch'. Releases are cut from main."
}

# Untracked files are ignored on purpose: only the two version files are staged,
# so a scratch file lying around cannot end up in the release.
if (Invoke-Git status --porcelain --untracked-files=no) {
    Fail "There are uncommitted changes to tracked files. Commit or stash them first."
}

Invoke-Git fetch --quiet origin --tags | Out-Null

if (Invoke-Git tag -l $tag) { Fail "Tag $tag already exists locally." }
if (Invoke-Git ls-remote --tags origin $tag) { Fail "Tag $tag already exists on origin." }

$behind = (Invoke-Git rev-list --count "HEAD..origin/main").Trim()
if ($behind -ne "0") {
    Fail "main is $behind commit(s) behind origin. Pull first."
}

Good "on main, clean, up to date, and $tag is free"

# ------------------------------------------------------------------- the tests

if ($SkipTests) {
    Note "Skipping the tests. The release workflow runs them anyway, but a"
    Note "failure there happens after the tag is already public."
}
else {
    Step "Running the tests"

    $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) { $python = "python" }

    Push-Location (Join-Path $PSScriptRoot "service")
    try {
        & $python -m pytest -q
        if ($LASTEXITCODE -ne 0) { Fail "The Python tests failed. Nothing has been changed." }
    }
    finally { Pop-Location }

    if (Get-Command node -ErrorAction SilentlyContinue) {
        Push-Location (Join-Path $PSScriptRoot "extension")
        try {
            & node --test | Out-Null
            if ($LASTEXITCODE -ne 0) { Fail "The extension tests failed. Nothing has been changed." }
        }
        finally { Pop-Location }
        Good "both suites pass"
    }
    else {
        Note "node not found, so only the Python suite ran"
    }
}

# --------------------------------------------------------------------- the cut

if ($DryRun) {
    Step "Dry run, so stopping here"
    Note "Would set $InitFile and $ManifestFile to $Version"
    Note "Would commit, tag $tag, and push both to origin"
    Write-Host ""
    exit 0
}

Step "Bumping the version"

Write-Text $InitFile ($initText -replace '(__version__ = ")[\d.]+(")', "`${1}$Version`${2}")
Write-Text $ManifestFile ($manifestText -replace '("version":\s*")[\d.]+(")', "`${1}$Version`${2}")

# The workflow compares these against the tag, so catch a bad edit here rather
# than in a failed build three minutes from now.
foreach ($file in @($InitFile, $ManifestFile)) {
    if ((Read-Text $file) -notmatch [regex]::Escape($Version)) {
        Invoke-Git checkout -- $InitFile $ManifestFile | Out-Null
        Fail "Bumping $file did not take. Nothing has been changed."
    }
}

Good "$InitFile and $ManifestFile now read $Version"

Step "Committing and tagging"

Invoke-Git add $InitFile $ManifestFile | Out-Null
Invoke-Git commit -q -m "Release $tag" | Out-Null
Invoke-Git tag -a $tag -m "Kotoba $tag" | Out-Null

Good "committed and tagged $tag"

Step "Pushing"

& git push --quiet origin main 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "`nThe push failed, and the commit and tag only exist here." -ForegroundColor Red
    Write-Host "Undo them with:" -ForegroundColor Red
    Write-Host "    git tag -d $tag; git reset --hard HEAD~1`n" -ForegroundColor Red
    exit 1
}

& git push --quiet origin $tag 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "`nmain went up but the tag did not, so nothing is building." -ForegroundColor Red
    Write-Host "Retry with:" -ForegroundColor Red
    Write-Host "    git push origin $tag`n" -ForegroundColor Red
    exit 1
}

Good "pushed main and $tag"

Write-Host "`nGitHub is now building $tag." -ForegroundColor Green
Write-Host "  $ActionsUrl"

if ($Watch) {
    Step "Waiting for the build"
    $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) { $python = "python" }

    Push-Location (Join-Path $PSScriptRoot "service")
    try { & $python tests/smoke_release.py $tag }
    finally { Pop-Location }
}
else {
    Note "Follow it with: cd service; python tests/smoke_release.py $tag"
    Note "Or pass -Watch next time to wait for it here."
}

Write-Host ""
