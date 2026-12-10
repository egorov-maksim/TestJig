Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder

' Port from config.json (default 5000)
port = "5000"
If fso.FileExists(folder & "\config.json") Then
  Set re = New RegExp
  re.Pattern = """port""\s*:\s*(\d+)"
  Set m = re.Execute(fso.OpenTextFile(folder & "\config.json").ReadAll)
  If m.Count > 0 Then port = m(0).SubMatches(0)
End If
url = "http://127.0.0.1:" & port

Function IsUp()
  On Error Resume Next
  Set http = CreateObject("MSXML2.ServerXMLHTTP")
  http.setTimeouts 1000, 1000, 1000, 1000
  http.open "GET", url, False
  http.send
  IsUp = (Err.Number = 0 And http.status = 200)
  On Error GoTo 0
End Function

If Not fso.FileExists(folder & "\config.json") Then
  MsgBox "config.json not found. Copy config.example.json to config.json and edit it first.", 48, "SmartWing"
  WScript.Quit
End If
If Not fso.FileExists(folder & "\.venv\Scripts\pythonw.exe") Then
  MsgBox "The app is not installed yet (.venv missing). Follow the setup steps in the guide first.", 48, "SmartWing"
  WScript.Quit
End If

' Already running: just open the page
If IsUp() Then
  shell.Run url
  WScript.Quit
End If

' Run the app with no window (0 = hidden). Output goes to smartwing.log.
shell.Run """" & folder & "\.venv\Scripts\pythonw.exe"" """ & folder & "\app.py""", 0, False

' Wait up to ~20 s for it to answer, then open the browser
For i = 1 To 20
  WScript.Sleep 1000
  If IsUp() Then
    shell.Run url
    WScript.Quit
  End If
Next
MsgBox "SmartWing did not start. Open smartwing.log in the app folder, or run start.bat to see the error.", 48, "SmartWing"
