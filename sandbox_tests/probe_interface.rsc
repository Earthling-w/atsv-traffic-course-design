// Probe: does overriding INTERFACE macro auto-run at startup and Exit()?
Macro "INTERFACE"
    lf = OpenFile("<repo-root>\\sandbox_tests\\probe_interface.log", "w")
    if lf <> null then do
        WriteLine(lf, "STATUS=INTERFACE_RAN")
        CloseFile(lf)
    end
    Exit()
EndMacro
