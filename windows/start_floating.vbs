Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
trayScript = fso.BuildPath(scriptDir, "scyrox_tray.py")

On Error Resume Next
shell.Run "pythonw.exe """ & trayScript & """ --floating", 0, False
If Err.Number <> 0 Then
    Err.Clear
    shell.Run "pyw.exe -3 """ & trayScript & """ --floating", 0, False
End If
On Error GoTo 0
