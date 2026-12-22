' Opens Personal Finance without showing any console window (pythonw has none; the
' window style must stay 1, otherwise the app window inherits "hidden" and never shows).
Set sh = CreateObject("WScript.Shell")
folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = folder
sh.Run "pythonw """ & folder & "\desktop.py""", 1, False
