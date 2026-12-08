using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

public sealed class LmwCiOwnedProcess : IDisposable {
    [StructLayout(LayoutKind.Sequential)] struct SecurityAttributes {
        public int Length; public IntPtr Descriptor; [MarshalAs(UnmanagedType.Bool)] public bool Inherit;
    }
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)] struct StartupInfo {
        public uint Size; public string Reserved; public string Desktop; public string Title;
        public uint X, Y, XSize, YSize, XCount, YCount, Fill, Flags;
        public ushort Show, ReservedSize; public IntPtr ReservedPointer, Input, Output, Error;
    }
    [StructLayout(LayoutKind.Sequential)] struct StartupInfoEx { public StartupInfo Info; public IntPtr Attributes; }
    [StructLayout(LayoutKind.Sequential)] struct ProcessInfo { public IntPtr Process, Thread; public uint ProcessId, ThreadId; }
    [StructLayout(LayoutKind.Sequential)] struct BasicLimit {
        public long ProcessTime, JobTime; public uint Flags; public UIntPtr MinimumWorkingSet, MaximumWorkingSet;
        public uint ActiveLimit; public UIntPtr Affinity; public uint Priority, Scheduling;
    }
    [StructLayout(LayoutKind.Sequential)] struct IoCounters { public ulong ReadOps, WriteOps, OtherOps, ReadBytes, WriteBytes, OtherBytes; }
    [StructLayout(LayoutKind.Sequential)] struct ExtendedLimit {
        public BasicLimit Basic; public IoCounters Io; public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }
    [StructLayout(LayoutKind.Sequential)] struct Accounting {
        public long User, Kernel, PeriodUser, PeriodKernel; public uint PageFaults, Total, Active, Terminated;
    }
    [StructLayout(LayoutKind.Sequential)] struct FileInformation {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
        public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetFileInformationByHandle(IntPtr file, out FileInformation information);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool CreatePipe(out IntPtr read, out IntPtr write, ref SecurityAttributes attributes, uint size);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetHandleInformation(IntPtr handle, uint mask, uint flags);
    [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job, int kind, ref ExtendedLimit information, uint length);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr job, int kind, out Accounting information, uint length, IntPtr returned);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool TerminateJobObject(IntPtr job, uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool TerminateProcess(IntPtr process, uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern uint WaitForSingleObject(IntPtr handle, uint milliseconds);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr process, out uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern uint ResumeThread(IntPtr thread);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr list, int count, int flags, ref IntPtr size);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr list, uint flags, IntPtr attribute, IntPtr value, IntPtr size, IntPtr previous, IntPtr returned);
    [DllImport("kernel32.dll")] static extern void DeleteProcThreadAttributeList(IntPtr list);
    [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)] static extern bool CreateProcessW(
        string application, StringBuilder command, IntPtr processAttributes, IntPtr threadAttributes,
        [MarshalAs(UnmanagedType.Bool)] bool inherit, uint flags, IntPtr environment, string directory,
        ref StartupInfoEx startup, out ProcessInfo information);

    IntPtr process = IntPtr.Zero, job = IntPtr.Zero;
    bool disposed;
    bool startupFailedSafely;
    int id;
    public ProcessStartInfo StartInfo { get; set; }
    public StreamWriter StandardInput { get; private set; }
    public StreamReader StandardOutput { get; private set; }
    public StreamReader StandardError { get; private set; }
    public int Id { get { return id; } }
    public static uint FileLinkCount(string path) {
        using (FileStream file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
            FileInformation information;
            if (!GetFileInformationByHandle(file.SafeFileHandle.DangerousGetHandle(), out information)) throw new InvalidOperationException("owned_file_link_query_failed");
            return information.Links;
        }
    }
    public IntPtr Handle { get { return process; } }
    public bool HasOwnedProcess { get { return process != IntPtr.Zero; } }
    public bool StartupFailedSafely { get { return startupFailedSafely; } }
    public bool HasExited {
        get {
            if (process == IntPtr.Zero) return true;
            uint result = WaitForSingleObject(process, 0);
            if (result == 0) return true;
            if (result == 258) return false;
            throw new InvalidOperationException("owned_process_wait_failed");
        }
    }
    public int ExitCode {
        get { uint code; if (!GetExitCodeProcess(process, out code)) throw new InvalidOperationException("owned_exit_code_failed"); return unchecked((int)code); }
    }
    public bool JobEmpty {
        get {
            if (job == IntPtr.Zero) return !HasOwnedProcess;
            Accounting info;
            if (!QueryInformationJobObject(job, 1, out info, (uint)Marshal.SizeOf(typeof(Accounting)), IntPtr.Zero)) throw new InvalidOperationException("owned_job_query_failed");
            return info.Active == 0;
        }
    }
    static void Close(ref IntPtr handle) { if (handle != IntPtr.Zero) { CloseHandle(handle); handle = IntPtr.Zero; } }
    static FileStream Stream(ref IntPtr handle, FileAccess access) {
        SafeFileHandle safe = new SafeFileHandle(handle, true); handle = IntPtr.Zero;
        try { return new FileStream(safe, access, 4096, false); } catch { safe.Dispose(); throw; }
    }
    public bool Start() {
        if (process != IntPtr.Zero || disposed || StartInfo == null) throw new InvalidOperationException("owned_start_invalid");
        IntPtr inputRead=IntPtr.Zero, inputWrite=IntPtr.Zero, outputRead=IntPtr.Zero, outputWrite=IntPtr.Zero, errorRead=IntPtr.Zero, errorWrite=IntPtr.Zero;
        IntPtr attributeMemory=IntPtr.Zero, handleMemory=IntPtr.Zero, thread=IntPtr.Zero;
        bool attributesInitialized=false;
        try {
            job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) throw new InvalidOperationException("owned_job_create_failed");
            ExtendedLimit limits = new ExtendedLimit(); limits.Basic.Flags = 0x2000; // KILL_ON_JOB_CLOSE, no breakaway.
            if (!SetInformationJobObject(job, 9, ref limits, (uint)Marshal.SizeOf(typeof(ExtendedLimit)))) throw new InvalidOperationException("owned_job_limit_failed");
            SecurityAttributes security = new SecurityAttributes(); security.Length=Marshal.SizeOf(typeof(SecurityAttributes)); security.Inherit=true;
            if (!CreatePipe(out inputRead,out inputWrite,ref security,0) || !CreatePipe(out outputRead,out outputWrite,ref security,0) || !CreatePipe(out errorRead,out errorWrite,ref security,0)) throw new InvalidOperationException("owned_pipe_create_failed");
            if (!SetHandleInformation(inputWrite,1,0) || !SetHandleInformation(outputRead,1,0) || !SetHandleInformation(errorRead,1,0)) throw new InvalidOperationException("owned_pipe_inheritance_failed");
            IntPtr size=IntPtr.Zero; InitializeProcThreadAttributeList(IntPtr.Zero,1,0,ref size);
            if (size == IntPtr.Zero) throw new InvalidOperationException("owned_handle_list_failed");
            attributeMemory=Marshal.AllocHGlobal(size);
            if (!InitializeProcThreadAttributeList(attributeMemory,1,0,ref size)) throw new InvalidOperationException("owned_handle_list_failed");
            attributesInitialized=true;
            handleMemory=Marshal.AllocHGlobal(IntPtr.Size*3);
            Marshal.WriteIntPtr(handleMemory,0,inputRead); Marshal.WriteIntPtr(handleMemory,IntPtr.Size,outputWrite); Marshal.WriteIntPtr(handleMemory,IntPtr.Size*2,errorWrite);
            if (!UpdateProcThreadAttribute(attributeMemory,0,new IntPtr(0x20002),handleMemory,new IntPtr(IntPtr.Size*3),IntPtr.Zero,IntPtr.Zero)) throw new InvalidOperationException("owned_handle_list_failed");
            StartupInfoEx startup=new StartupInfoEx(); startup.Info.Size=(uint)Marshal.SizeOf(typeof(StartupInfoEx));
            startup.Info.Flags=0x100; startup.Info.Input=inputRead; startup.Info.Output=outputWrite; startup.Info.Error=errorWrite; startup.Attributes=attributeMemory;
            if (StartInfo.FileName.IndexOf('"') >= 0) throw new InvalidOperationException("owned_executable_invalid");
            StringBuilder command=new StringBuilder("\""+StartInfo.FileName+"\" "+StartInfo.Arguments);
            ProcessInfo information;
            if (!CreateProcessW(StartInfo.FileName,command,IntPtr.Zero,IntPtr.Zero,true,0x08080004,IntPtr.Zero,StartInfo.WorkingDirectory,ref startup,out information)) throw new InvalidOperationException("owned_process_create_failed");
            process=information.Process; thread=information.Thread; id=unchecked((int)information.ProcessId);
            // The interpreter and its venv launcher cannot create any child until membership is fixed.
            if (!AssignProcessToJobObject(job,process)) throw new InvalidOperationException("owned_job_assignment_failed");
            StandardInput=new StreamWriter(Stream(ref inputWrite,FileAccess.Write),new UTF8Encoding(false));
            StandardOutput=new StreamReader(Stream(ref outputRead,FileAccess.Read),new UTF8Encoding(false),true);
            StandardError=new StreamReader(Stream(ref errorRead,FileAccess.Read),new UTF8Encoding(false),true);
            Close(ref inputRead); Close(ref outputWrite); Close(ref errorWrite);
            if (ResumeThread(thread) == UInt32.MaxValue) throw new InvalidOperationException("owned_process_resume_failed");
            return true;
        } catch {
            // Any startup failure terminates our still-suspended root as well as any assigned members.
            if (job != IntPtr.Zero) TerminateJobObject(job,1);
            if (process != IntPtr.Zero) {
                TerminateProcess(process,1);
                if (WaitForSingleObject(process,5000) != 0) throw new InvalidOperationException("owned_start_cleanup_failed");
            }
            if (!WaitForOwnedJobEmpty(5000)) throw new InvalidOperationException("owned_start_cleanup_failed");
            if (StandardInput != null) StandardInput.Dispose();
            if (StandardOutput != null) StandardOutput.Dispose();
            if (StandardError != null) StandardError.Dispose();
            startupFailedSafely=true;
            throw;
        } finally {
            Close(ref thread); Close(ref inputRead); Close(ref inputWrite); Close(ref outputRead); Close(ref outputWrite); Close(ref errorRead); Close(ref errorWrite);
            if (attributesInitialized) DeleteProcThreadAttributeList(attributeMemory);
            if (attributeMemory != IntPtr.Zero) Marshal.FreeHGlobal(attributeMemory);
            if (handleMemory != IntPtr.Zero) Marshal.FreeHGlobal(handleMemory);
        }
    }
    public bool WaitForExit(int milliseconds) {
        if (process == IntPtr.Zero) return true;
        uint result=WaitForSingleObject(process,(uint)milliseconds);
        if (result == 0) return true; if (result == 258) return false;
        throw new InvalidOperationException("owned_process_wait_failed");
    }
    public void Kill() { if (!HasExited && !TerminateProcess(process,1) && !HasExited) throw new InvalidOperationException("owned_child_stop_failed"); }
    public void TerminateOwnedJob() { if (job != IntPtr.Zero && !TerminateJobObject(job,1)) throw new InvalidOperationException("owned_job_stop_failed"); }
    public bool WaitForOwnedJobEmpty(int milliseconds) {
        Stopwatch watch=Stopwatch.StartNew();
        while (!JobEmpty) {
            long remaining=milliseconds-watch.ElapsedMilliseconds;
            if (remaining <= 0) return false;
            Thread.Sleep((int)Math.Min(10,remaining));
        }
        return true;
    }
    public void Dispose() {
        if (disposed) return;
        TerminateOwnedJob();
        if (!HasExited) Kill();
        if (!WaitForExit(5000) || !WaitForOwnedJobEmpty(5000)) throw new InvalidOperationException("owned_dispose_cleanup_failed");
        if (StandardInput != null) StandardInput.Dispose();
        if (StandardOutput != null) StandardOutput.Dispose();
        if (StandardError != null) StandardError.Dispose();
        Close(ref process); Close(ref job); disposed=true;
    }
}
