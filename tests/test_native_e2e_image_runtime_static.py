"""Static checks of the native-e2e image runtime inputs (CAP-0174 WI-04).

The image build and guest provisioning act on Hyper-V and a VM, so they never run here:
these checks pin the Visual C++ runtime the guest needs, the failure message of the
test-phrase step and the licence query's retry while the licensing service stops.
"""

from __future__ import annotations

import base64
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "tools" / "native-e2e" / "host"
GUEST = ROOT / "tools" / "native-e2e" / "guest"


def code(path: Path) -> str:
    """PowerShell source without comment-help blocks and line comments."""
    text = re.sub(r"<#.*?#>", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    return "\n".join(line.split(" #", 1)[0] for line in lines)


def test_the_guest_installs_the_signed_vc_runtime_before_python() -> None:
    # The second build failed in step test-phrase: onnxruntime (Piper) imports MSVCP140.dll,
    # which a clean Windows has not got.
    host = code(HOST / "New-NativeE2eImage.ps1")
    fetch = host[host.index("function Get-VcRedist") :]
    fetch = fetch[: fetch.index("\n}\n")]
    assert "$VcRedistUrl = 'https://aka.ms/vs/17/release/vc_redist.x64.exe'" in host
    assert (
        "if ($signature.Status -ne 'Valid' -or "
        "$signature.SignerCertificate.Subject -notlike 'CN=Microsoft Corporation,*') {"
    ) in fetch
    assert "sha256 = Get-NativeE2eSha256 $file" in fetch
    assert "$vcRedist = Get-VcRedist $payload" in host and "vc_redist        = $vcRedist" in host
    assert "vc_redist_sha256       = $vcRedist.sha256" in host
    assert "vc_redist_version      = $vcRedist.version" in host
    guest = code(GUEST / "provision.ps1")
    step = guest[guest.index("Invoke-Step 'vc-redist'") : guest.index("Invoke-Step 'python'")]
    assert guest.index("Invoke-Step 'vc-redist'") < guest.index("Invoke-Step 'test-phrase'")
    assert (
        "$redist = Join-Path $Setup $inputs.vc_redist.file\n        Assert-Signed $redist" in step
    )
    assert "@('/install', '/quiet', '/norestart')" in step and "-Wait -PassThru" in step
    assert "if (@(0, 1638, 3010) -notcontains $process.ExitCode)" in step
    assert "$inputs.vc_redist.file" in guest[guest.index("Invoke-Step 'cleanup'") :]


def test_a_test_phrase_failure_names_its_stderr() -> None:
    source = code(GUEST / "provision.ps1")
    step = source[source.index("Invoke-Step 'test-phrase'") : source.index("Invoke-Step 'runner'")]
    assert "@(Invoke-NativeCaptured 'make_test_phrase.py' $venvPython @('-I'," in step
    assert "Where-Object { $_ -like '{*' } | Select-Object -Last 1" in step
    helper = source[source.index("function Invoke-NativeCaptured") :]
    helper = helper[: helper.index("\n}\n")]
    # Windows PowerShell 5.1 turns redirected native stderr into a terminating error under Stop.
    run = helper.index("& $FilePath @Arguments 2>&1")
    assert helper.index("$ErrorActionPreference = 'Continue'") < run
    assert run < helper.index("$output | Out-Host") < helper.index("if ($LASTEXITCODE -ne 0) {")
    failed = (
        'throw ("$Name exited with code ${LASTEXITCODE}: " + (($output | Select-Object -Last 4)'
    )
    assert helper.index("if ($LASTEXITCODE -ne 0) {") < helper.index(failed)
    # Every other native step (pip install, venv, icacls, ...) goes through the same capture.
    native = source[source.index("function Invoke-Native(") :]
    native = native[: native.index("\n}\n")]
    assert "Invoke-NativeCaptured $FilePath $FilePath $Arguments | Out-Null" in native
    assert "& $FilePath" not in native
    assert helper.endswith("\n    return $output")  # the test phrase reads the JSON line from it


def licence_query_run(failures: int) -> list[str]:
    """Run the guest's Get-WindowsLicence against a stub that fails ``failures`` times."""
    exe = shutil.which("powershell") or shutil.which("pwsh")
    if exe is None:
        pytest.skip("PowerShell is not installed")
    source = (GUEST / "activation.ps1").read_text(encoding="utf-8")  # dot-sourced by provision
    function = source[source.index("function Get-WindowsLicence") :]
    function = function[: function.index("\n}\n") + 3]
    stopping = (
        "The Software Licensing Service reported that the operation cannot be completed "
        "because the service is stopping."
    )
    body = f"""
    $ErrorActionPreference = 'Stop'
    $WindowsAppId = 'app'
    $script:calls = 0
    function Start-Sleep {{ }}
    function Get-CimInstance {{
        $script:calls++
        if ($script:calls -le {failures}) {{ throw '{stopping}' }}
        [pscustomobject]@{{ LicenseStatus = 1 }}
    }}
    {function}
    try {{ 'status=' + (Get-WindowsLicence).LicenseStatus }} catch {{ 'error=' + $_.Exception.Message }}
    'calls=' + $script:calls
    """
    encoded = base64.b64encode(body.encode("utf-16-le")).decode("ascii")
    completed = subprocess.run(
        [
            exe,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return [line for line in completed.stdout.splitlines() if "=" in line]


def test_the_licence_query_rides_out_a_stopping_licensing_service() -> None:
    # The third build failed in step activation: sppsvc stops itself when idle, and the
    # licence query outside the Activate retry loop hit it while it was stopping.
    assert licence_query_run(2) == ["status=1", "calls=3"]
    assert licence_query_run(0) == ["status=1", "calls=1"]
    outcome = licence_query_run(99)
    assert outcome[0].startswith("error=") and "service is stopping" in outcome[0]
    assert outcome[1] == "calls=6"  # bounded: about a minute, then the step fails


def test_cable_input_becomes_the_default_render_device_after_the_cables() -> None:
    # Run 46617321217: E-37 blocked, the VM's default render device was CABLE-A Input.
    guest = code(GUEST / "provision.ps1")
    audio = code(GUEST / "default-audio.ps1")
    assert ". (Join-Path $PSScriptRoot 'default-audio.ps1')" in guest
    at = guest.index("Invoke-Step 'default-render' { Set-DefaultRenderCableInput }")
    assert guest.index("Invoke-Step 'vb-cable-ab'") < at < guest.index("Invoke-Step 'test-phrase'")
    step = audio[audio.index("function Set-DefaultRenderCableInput") :]
    assert "Get-RenderEndpointId 'CABLE Input'" in step
    assert "[LianiqE2e.DefaultAudio]::SetRender($id)" in step
    assert "foreach ($role in 0, 1, 2)" in step and "if ($name -cne 'CABLE Input') {" in step
    assert "for (int role = 0; role < 3; role++)" in audio
    for forbidden in ("Install-Module", "PSGallery", "AudioDeviceCmdlets", "Invoke-WebRequest"):
        assert forbidden not in guest + audio
