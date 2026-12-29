using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
class Launcher {
 [STAThread] static void Main() {
  try {
   var home=AppDomain.CurrentDomain.BaseDirectory;
   var py=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),@"Programs\Python\Python310\pythonw.exe");
   var start=new ProcessStartInfo(File.Exists(py)?py:"pythonw.exe","-B -X utf8 app\\main.py");
   start.WorkingDirectory=home;
   start.UseShellExecute=false;
   start.CreateNoWindow=true;
   Process.Start(start);
  } catch(Exception e){MessageBox.Show(e.Message,"EconHarness");}
 }
}
