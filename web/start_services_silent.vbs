' Silent launcher for 愿成板 services (MCP HTTP bridge :8766 + Web UI :8765)
' Usage: double-click, or put a shortcut to this file in shell:startup for auto-start at login.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root
py = "E:\python\python.exe"
If Not fso.FileExists(py) Then py = "python"
sh.Run """" & py & """ """ & root & "\scripts\mcp_http.py"" --port 8766", 0, False
sh.Run """" & py & """ """ & root & "\web\server.py"" --port 8765", 0, False
