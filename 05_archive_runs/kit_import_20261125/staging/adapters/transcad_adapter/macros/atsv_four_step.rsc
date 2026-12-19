// ATSV TransCAD 6.0 Parameterized GISDK Macro (atsv_four_step.rsc)
// Compile with: C:\path\to\software\traffic\TransCAD6.0\GISDK\Toolbox\rsccw.exe -c -u compiled.dbd atsv_four_step.rsc

Macro "ATSV_RunFourStep" (job_ini_path)
    on error do
        ShowMessage("ATSV GISDK Error: " + GetLastError())
        Return(False)
    end

    // Read simple key=value job_ini_path (input_dbd, out_csv)
    if job_ini_path = null then Return(False)
    fptr = OpenFile(job_ini_path, "r")
    input_dbd = null
    out_csv = null
    while not FileAtEOF(fptr) do
        line = Trim(ReadLine(fptr))
        if Position(line, "input_dbd=") = 1 then input_dbd = Substring(line, 11, StringLength(line))
        if Position(line, "out_csv=") = 1 then out_csv = Substring(line, 9, StringLength(line))
    end
    CloseFile(fptr)

    if input_dbd = null or out_csv = null then Return(False)

    // Open standard geographic file (.dbd) and export link table to CSV for Python 3 bridge
    layers = GetDBLayers(input_dbd)
    link_layer = layers[2]
    view_name = OpenTable("ATSV_Links", "FFB", {input_dbd, link_layer})
    ExportView(view_name + "|", "CSV", out_csv, null, {{"CSV Header", "True"}})
    CloseView(view_name)
    Return(True)
EndMacro
