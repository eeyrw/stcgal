// Find strings containing substrings and decompile referencing functions
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.data.*;
import ghidra.program.model.mem.*;
import java.util.*;

public class StrRefs extends GhidraScript {
    public void run() throws Exception {
        String[] args = getScriptArgs();
        Listing listing = currentProgram.getListing();
        Memory mem = currentProgram.getMemory();
        DecompInterface di = new DecompInterface();
        DecompileOptions opts = new DecompileOptions();
        di.setOptions(opts);
        di.openProgram(currentProgram);
        Set<Function> funcs = new LinkedHashSet<>();
        DataIterator it = listing.getDefinedData(true);
        while (it.hasNext()) {
            Data d = it.next();
            if (d.getValue() instanceof String) {
                String s;
                try { s = (String)d.getValue(); } catch (Exception e) { continue; }
                for (String a : args) {
                    if (s.contains(a)) {
                        println("STRING " + d.getAddress() + " : " + s.replace("\n","\\n").substring(0, Math.min(120,s.length())));
                        ReferenceIterator ri = currentProgram.getReferenceManager().getReferencesTo(d.getAddress());
                        for (Reference r : ri) {
                            Address from = r.getFromAddress();
                            Function f = listing.getFunctionContaining(from);
                            println("  REF " + from + " func=" + (f!=null?f.getName()+"@"+f.getEntryPoint():"none"));
                            if (f != null) funcs.add(f);
                        }
                    }
                }
            }
        }
        for (Function f : funcs) {
            println("\n===== FUNCTION " + f.getName() + " @ " + f.getEntryPoint() + " =====");
            DecompileResults res = di.decompileFunction(f, 60, monitor);
            if (res != null && res.decompileCompleted()) {
                println(res.getDecompiledFunction().getC());
            } else {
                println("DECOMP FAIL " + (res!=null?res.getErrorMessage():"null"));
            }
        }
    }
}
