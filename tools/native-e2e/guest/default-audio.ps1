#Requires -Version 5.1
<#
.SYNOPSIS
    Default render device of the native-e2e guest (dot-sourced by provision.ps1).

.DESCRIPTION
    Makes the VB-Cable endpoint CABLE Input the Windows default playback device for the
    console, multimedia and communications roles and verifies it, so row E-37 can tell the
    notification sound apart from the call cables. Inline Core Audio COM, no module download.
#>

function Get-RenderEndpointId([string]$Name) {
    # MMDevice id of the active render endpoint whose PKEY_Device_DeviceDesc is $Name.
    $base = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render'
    foreach ($endpoint in @(Get-ChildItem -LiteralPath $base -ErrorAction SilentlyContinue)) {
        try {
            if (-not ((Get-ItemPropertyValue -LiteralPath $endpoint.PSPath -Name 'DeviceState') -band 1)) { continue }
            $desc = Get-ItemPropertyValue -LiteralPath (Join-Path $endpoint.PSPath 'Properties') `
                -Name '{a45c254e-df1c-4efd-8020-67d146a850e0},2'
            if ($desc -ceq $Name) { return '{0.0.0.00000000}.' + $endpoint.PSChildName }
        } catch { }
    }
    return $null
}

function Get-RenderEndpointName([string]$Id) {
    $key = $Id.Substring($Id.IndexOf('}.') + 2)
    $path = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\$key\Properties"
    return [string](Get-ItemPropertyValue -LiteralPath $path -Name '{a45c254e-df1c-4efd-8020-67d146a850e0},2')
}

# Default render endpoint via the Windows Core Audio COM interfaces, inline (no module download).
# IPolicyConfig is undocumented but stable since Windows 7; only the slot order matters.
$DefaultAudioSource = @'
using System;
using System.Runtime.InteropServices;
namespace LianiqE2e {
    [ComImport, Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPolicyConfig {
        [PreserveSig] int GetMixFormat(); [PreserveSig] int GetDeviceFormat(); [PreserveSig] int ResetDeviceFormat();
        [PreserveSig] int SetDeviceFormat(); [PreserveSig] int GetProcessingPeriod(); [PreserveSig] int SetProcessingPeriod();
        [PreserveSig] int GetShareMode(); [PreserveSig] int SetShareMode(); [PreserveSig] int GetPropertyValue();
        [PreserveSig] int SetPropertyValue();
        [PreserveSig] int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string id, int role);
    }
    [ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")] class PolicyConfigClient { }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDevice {
        [PreserveSig] int Activate(); [PreserveSig] int OpenPropertyStore();
        [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
    }
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMMDeviceEnumerator {
        [PreserveSig] int EnumAudioEndpoints();
        [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice device);
    }
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator { }
    public static class DefaultAudio {
        // Roles: 0 console, 1 multimedia, 2 communications.
        public static void SetRender(string id) {
            var policy = (IPolicyConfig)new PolicyConfigClient();
            for (int role = 0; role < 3; role++) { Marshal.ThrowExceptionForHR(policy.SetDefaultEndpoint(id, role)); }
        }
        public static string GetRender(int role) {
            var enumerator = (IMMDeviceEnumerator)new MMDeviceEnumerator();
            IMMDevice device;
            Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, role, out device));
            string id;
            Marshal.ThrowExceptionForHR(device.GetId(out id));
            return id;
        }
    }
}
'@

function Set-DefaultRenderCableInput {
    # The vendor setups make the last installed cable the Windows default render device; the
    # notification sound must not land on a call cable (E-37), so CABLE Input becomes the
    # default for all three roles and the build fails if a call cable stays default.
    $id = Get-RenderEndpointId 'CABLE Input'
    if ($null -eq $id) { throw 'The render endpoint CABLE Input is missing.' }
    Add-Type -TypeDefinition $DefaultAudioSource
    [LianiqE2e.DefaultAudio]::SetRender($id)
    foreach ($role in 0, 1, 2) {
        $name = Get-RenderEndpointName ([LianiqE2e.DefaultAudio]::GetRender($role))
        if ($name -cne 'CABLE Input') {
            throw "The default render device (role $role) is '$name', not CABLE Input; E-37 needs a default other than CABLE-A/CABLE-B."
        }
    }
    Write-Host 'Default render device: CABLE Input (console, multimedia, communications).'
}
