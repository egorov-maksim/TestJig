Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder
' Run the app with no window (0 = hidden). Output goes to smartwing.log.
shell.Run """" & folder & "\.venv\Scripts\pythonw.exe"" """ & folder & "\app.py""", 0, False
