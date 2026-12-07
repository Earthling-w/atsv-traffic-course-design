//--------------------------------------------------------------------
//--------------------------------------------------------------------
// The INTERFACE macro is run automatically when Maptitude is 
// launched. 

Macro "INTERFACE"

    MinimizeWindow("Frame|")
    SetMapUnits("Miles")
    SetSearchPath("tutorial\\")

    // Set up the frame closing macro.  See below.

    SetDefaults({{"Close", "Close Frame"}})

    // Open the map used by this application

    OpenMap("gisdk\\samples\\dde\\bmp_svr.map",)

    // Change its size to the size required by the client
    
    SetWindowSizePixels(, 340, 270)

    // Change the current layer to the cities and towns layer

    SetLayer("Cities & Towns")

    // When this interface macro completes, the program enters a
    // waiting state where it can receive commands from the client

endMacro

//--------------------------------------------------------------------
//--------------------------------------------------------------------
// The Get Map macro is run by the client to retrieve a map of a
// particular Connecticut town.

Macro "Get Map"

    // Read the information transferred from the client program

    file = OpenFile("gisdk\\samples\\dde\\bmp_svr.tmp", "r")
    town_name = ReadLine(file)
    CloseFile(file)
    DeleteFile("gisdk\\samples\\dde\\bmp_svr.tmp")

    // Convert the town_name to upper case

    town_name = Upper(town_name)

    // Locate the county specified by the client

    rh = LocateRecord("Cities & Towns|", "[City Name]", {town_name},)

    if rh = null then Return() // No matching record was found

    // Read the name of the town located

    layer = "Cities & Towns"
    name = layer.[City Name]

    // Check that the name matches the name requested 

    if Substring(name, 1, Len(town_name)) <> town_name then Return()

    // Send the name of the town found back to the client

    file = OpenFile("gisdk\\samples\\dde\\bmp_svr.tmp", "w")
    WriteLine(file, Proper(name))
    CloseFile(file)

    // Zoom to that town

    scope = GetRecordScope(rh)
    scope.width = 15.1  // miles
    scope.height = 15.1 // miles
    SetMapScope(,scope)

    RedrawMap()

    // Copy the map to the clipboard

    CopyMapToClipboard(,)

endMacro

//--------------------------------------------------------------------
//--------------------------------------------------------------------
// The Close Frame macro is run when the user chooses Close from the
// system menu on the Maptitude icon.  By returning a non-null value,
// the Close Frame macro prevents Maptitude from closing.

Macro "Close Frame"

    Return(1) // Refuse to close

endMacro

//--------------------------------------------------------------------
//--------------------------------------------------------------------
// The Shutdown macro is run by the client when it exits, to cause
// Maptitude to exit at the same time.

Macro "Shutdown"

    Exit()

endMacro

//--------------------------------------------------------------------
//--------------------------------------------------------------------
// This macro is used to detect a running Maptitude when the 
// client program starts.  If Maptitude is running, it might be
// running with the wrong interface, so the client refuses to start.
// Maptitude can run this macro even when it isn't using this
// interface, but if Maptitude is not running at all, the client
// program can detect this, and launch it.

Macro "BMP_SVR Dummy"

    Return()

endMacro
