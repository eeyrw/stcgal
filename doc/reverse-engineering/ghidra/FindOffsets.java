import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.scalar.*;
import java.util.*;
public class FindOffsets extends GhidraScript {
    public void run() throws Exception {
        Set<Long> targets = new HashSet<>();
        for (String a: getScriptArgs()) targets.add(Long.decode(a));
        InstructionIterator it = currentProgram.getListing().getInstructions(true);
        while (it.hasNext()) {
            Instruction ins = it.next();
            for (int i=0;i<ins.getNumOperands();i++)
              for (Object o : ins.getOpObjects(i))
                if (o instanceof Scalar && targets.contains(((Scalar)o).getUnsignedValue())) {
                    Function f = getFunctionContaining(ins.getAddress());
                    println(ins.getAddress()+" "+ins.toString()+"  func="+(f!=null?f.getName()+"@"+f.getEntryPoint():"none"));
                }
        }
    }
}
