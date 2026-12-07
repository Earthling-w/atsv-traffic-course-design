// Probe: does overriding INTERFACE macro auto-run at startup and Exit()?
Macro "INTERFACE"
    lf = OpenFile("D:\\TRAFFIC_STUDY\\ATSV\\sandbox_tests\\probe_interface.log", "w")
    if lf <> null then do
        WriteLine(lf, "STATUS=INTERFACE_RAN")
        CloseFile(lf)
    end
    Exit()
EndMacro
