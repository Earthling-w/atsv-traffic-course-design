// ATSV TransCAD 6.0 Parameterized GISDK Macro (atsv_four_step.rsc)
// Compile with: F:\study\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe -c -u compiled.dbd atsv_four_step.rsc
//
// 生产硬化要点（真机压测结论）：
//   1) 参数优先取 -ai 位置参数，其次取环境变量 ATSV_JOB_INI（-ai 不保证透传位置参数）；
//   1b) 路段表数据文件/字典由 ATSV_DATA_FILE / ATSV_DICT_FILE 注入（.dbd 仅为容器）；
//   2) 日志路径由 ATSV_MACRO_LOG 注入，禁止 ShowMessage（无人值守会模态阻塞）；
//   3) 仅使用内联 OpenFile/WriteLine 写状态，不调用其它宏（裸名调用会导致编译 rc=1）；
//   4) 所有分支末尾统一 Exit()，保证 tcw.exe 自行退出，不滞留消息循环。

Macro "ATSV_RunFourStep" (arg_ini)
    log_path = GetEnvironmentVariable("ATSV_MACRO_LOG")
    if log_path = null or log_path = "" then log_path = "D:\\TRAFFIC_STUDY\\ATSV\\sandbox_tests\\atsv_macro_status.log"

    on error do
        err_msg = GetLastError()
        lf = OpenFile(log_path, "a")
        if lf <> null then do
            WriteLine(lf, "STATUS=ERROR|" + err_msg)
            CloseFile(lf)
        end
        Exit()
    end

    job_ini_path = arg_ini
    if job_ini_path = null or job_ini_path = "" then job_ini_path = GetEnvironmentVariable("ATSV_JOB_INI")

    lf = OpenFile(log_path, "w")
    if lf <> null then do
        if job_ini_path = null then
            WriteLine(lf, "STATUS=START|INI=NULL")
        else
            WriteLine(lf, "STATUS=START|INI=" + job_ini_path)
        CloseFile(lf)
    end

    if job_ini_path = null or job_ini_path = "" then do
        lf = OpenFile(log_path, "a")
        if lf <> null then do
            WriteLine(lf, "STATUS=FAIL|REASON=EMPTY_JOB_INI")
            CloseFile(lf)
        end
        Exit()
    end

    fptr = OpenFile(job_ini_path, "r")
    input_dbd = null
    out_csv = null
    while not FileAtEOF(fptr) do
        line = Trim(ReadLine(fptr))
        if Position(line, "input_dbd=") = 1 then input_dbd = Substring(line, 11, StringLength(line))
        if Position(line, "out_csv=") = 1 then out_csv = Substring(line, 9, StringLength(line))
    end
    CloseFile(fptr)

    if input_dbd = null or out_csv = null then do
        lf = OpenFile(log_path, "a")
        if lf <> null then do
            WriteLine(lf, "STATUS=FAIL|REASON=BAD_JOB_INI")
            CloseFile(lf)
        end
        Exit()
    end

    // `.dbd` 只是 V3.00 容器；真实路段表在同名 `.bin`，字典为同名 `.DCB`。
    data_file = GetEnvironmentVariable("ATSV_DATA_FILE")
    dict_file = GetEnvironmentVariable("ATSV_DICT_FILE")
    if data_file = null or data_file = "" then data_file = input_dbd

    lf = OpenFile(log_path, "a")
    if lf <> null then do
        WriteLine(lf, "STATUS=DATA|FILE=" + data_file)
        CloseFile(lf)
    end

    if dict_file = null or dict_file = "" then
        view_name = OpenTable("ATSV_Links", "FFB", {data_file})
    else
        view_name = OpenTable("ATSV_Links", "FFB", {data_file, dict_file})

    if view_name = null then do
        lf = OpenFile(log_path, "a")
        if lf <> null then do
            WriteLine(lf, "STATUS=FAIL|REASON=OPENTABLE_NULL")
            CloseFile(lf)
        end
        Exit()
    end

    ExportView(view_name + "|", "CSV", out_csv, null, {{"CSV Header", "True"}})
    CloseView(view_name)

    lf = OpenFile(log_path, "a")
    if lf <> null then do
        WriteLine(lf, "STATUS=OK|CSV=" + out_csv)
        CloseFile(lf)
    end
    Exit()
EndMacro
