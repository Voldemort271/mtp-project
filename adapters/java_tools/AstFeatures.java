import com.github.javaparser.Position;
import com.github.javaparser.Range;
import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;

/**
 * Compute approximate ast_depth and parent_node_type for mutation positions.
 *
 * Input positions file: lines of "mutant_no<TAB>line<TAB>column" (1-based
 * line/column). Output CSV: mutant_no,ast_depth,parent_node_type.
 */
public class AstFeatures {
    private static final class Meta {
        final int depth;
        final String parent;

        Meta(int depth, String parent) {
            this.depth = depth;
            this.parent = parent;
        }
    }

    private static boolean contains(Range range, Position position) {
        Position begin = range.begin;
        Position end = range.end;
        if (position.line < begin.line || position.line > end.line) {
            return false;
        }
        if (position.line == begin.line && position.column < begin.column) {
            return false;
        }
        if (position.line == end.line && position.column > end.column) {
            return false;
        }
        return true;
    }

    private static long span(Range range) {
        return ((long) (range.end.line - range.begin.line) << 20)
            + (range.end.column - range.begin.column);
    }

    private static Meta metadata(List<Node> nodes, int line, int column) {
        Position position = new Position(line, column);
        Node best = null;
        long bestSpan = Long.MAX_VALUE;
        for (Node node : nodes) {
            if (node.getRange().isEmpty()) {
                continue;
            }
            Range range = node.getRange().get();
            if (!contains(range, position)) {
                continue;
            }
            long current = span(range);
            if (current < bestSpan) {
                best = node;
                bestSpan = current;
            }
        }
        if (best == null) {
            // Fall back to any node starting on the same line (closest column).
            int bestDistance = Integer.MAX_VALUE;
            for (Node node : nodes) {
                if (node.getRange().isEmpty()) {
                    continue;
                }
                Range range = node.getRange().get();
                if (range.begin.line != line) {
                    continue;
                }
                int distance = Math.abs(range.begin.column - column);
                if (distance < bestDistance) {
                    best = node;
                    bestDistance = distance;
                    bestSpan = span(range);
                }
            }
        }
        if (best == null) {
            return new Meta(0, "Unknown");
        }
        int depth = 0;
        Node current = best;
        while (current.getParentNode().isPresent()) {
            depth++;
            current = current.getParentNode().get();
        }
        String parent = best.getParentNode()
            .map(node -> node.getClass().getSimpleName())
            .orElse("None");
        return new Meta(depth, parent);
    }

    public static void main(String[] args) throws Exception {
        Path sourcePath = Paths.get(args[0]);
        Path positionsPath = Paths.get(args[1]);
        CompilationUnit unit;
        try {
            unit = StaticJavaParser.parse(sourcePath);
        } catch (Throwable error) {
            for (String raw : Files.readAllLines(positionsPath)) {
                if (raw.trim().isEmpty()) {
                    continue;
                }
                String id = raw.split("\t", -1)[0];
                System.out.println(id + ",0,Unknown");
            }
            return;
        }
        List<Node> nodes = new ArrayList<>();
        for (Node node : unit.findAll(Node.class)) {
            if (node.getRange().isPresent()) {
                nodes.add(node);
            }
        }
        for (String raw : Files.readAllLines(positionsPath)) {
            if (raw.trim().isEmpty()) {
                continue;
            }
            String[] fields = raw.split("\t", -1);
            String id = fields[0];
            int line = Integer.parseInt(fields[1]);
            int column = Integer.parseInt(fields[2]);
            Meta meta = metadata(nodes, line, column);
            System.out.println(id + "," + meta.depth + "," + meta.parent);
        }
    }
}
