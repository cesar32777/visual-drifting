using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace VisualDriftingLauncher
{
    internal static class Program
    {
        private const string PythonWPath = @"D:\drifting-video\Video-Depth-Anything\.venv\Scripts\pythonw.exe";

        [STAThread]
        private static int Main()
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(
                Path.DirectorySeparatorChar,
                Path.AltDirectorySeparatorChar
            );
            string entryPath = Path.Combine(baseDir, "app", "__main__.py");

            if (!File.Exists(PythonWPath))
            {
                MessageBox.Show(
                    "No se encontró el intérprete de Python sin consola:\n\n" + PythonWPath +
                    "\n\nVerifica que el entorno virtual en D:\\drifting-video esté instalado.",
                    "Visual Drifting",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }

            if (!File.Exists(entryPath))
            {
                MessageBox.Show(
                    "No se encontró el archivo principal de la aplicación:\n\n" + entryPath +
                    "\n\nEjecuta VisualDrifting.exe desde la carpeta raíz del proyecto.",
                    "Visual Drifting",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }

            try
            {
                ProcessStartInfo psi = new ProcessStartInfo
                {
                    FileName = PythonWPath,
                    Arguments = "-m app",
                    WorkingDirectory = baseDir,
                    UseShellExecute = false,
                    CreateNoWindow = true
                };
                Process.Start(psi);
                return 0;
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "No se pudo iniciar Visual Drifting:\n\n" + ex.Message,
                    "Visual Drifting",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );
                return 1;
            }
        }
    }
}
