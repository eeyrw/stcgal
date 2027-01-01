import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.util.*;

public class AddrDecomp extends GhidraScript {
    public void run() throws Exception {
        DecompInterface di = new DecompInterface();
        DecompileOptions opts = new DecompileOptions();
        di.setOptions(opts);
        di.openProgram(currentProgram);
        Listing listing = currentProgram.getListing();
        for (String a : getScriptArgs()) {
            Address addr = currentProgram.getAddressFactory().getAddress(a);
            Function f = listing.getFunctionContaining(addr);
            if (f == null) {
                println("NO FUNCTION at " + addr);
                continue;
            }
            println("\n===== FUNCTION " + f.getName() + " @ " + f.getEntryPoint() + " (contains " + addr + ") =====");
            DecompileResults res = di.decompileFunction(f, 120, monitor);
            if (res != null && res.decompileCompleted()) println(res.getDecompiledFunction().getC());
            else println("DECOMP FAIL");
        }
    }
}
