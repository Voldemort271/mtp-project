import org.junit.runner.Description;
import org.junit.runner.JUnitCore;
import org.junit.runner.Request;
import org.junit.runner.Result;
import org.junit.runner.manipulation.Filter;

public class PerTestRunner {
    private static Result runFiltered(Class<?> cls, String method) {
        Request request = Request.aClass(cls).filterWith(new Filter() {
            @Override
            public boolean shouldRun(Description description) {
                if (description.isSuite()) {
                    return true;
                }
                String name = description.getMethodName();
                if (name == null) {
                    return false;
                }
                if (name.equals(method)) {
                    return true;
                }
                int bracket = name.indexOf('[');
                if (bracket >= 0) {
                    name = name.substring(0, bracket);
                }
                return name.equals(method);
            }

            @Override
            public String describe() {
                return "method " + method;
            }
        });
        return new JUnitCore().run(request);
    }

    private static Result runSpec(String spec) throws Exception {
        String[] parts = spec.split("::", 2);
        Class<?> cls = Class.forName(parts[0]);
        if (parts.length == 1) {
            return new JUnitCore().run(Request.aClass(cls));
        }
        String method = parts[1];
        try {
            Result result = new JUnitCore().run(Request.method(cls, method));
            if (result.getRunCount() > 0) {
                return result;
            }
        } catch (Throwable ignored) {
            // Parameterized/custom runners need the filtered class path below.
        }
        return runFiltered(cls, method);
    }

    public static void main(String[] args) {
        int failures = 0;
        for (String spec : args) {
            try {
                Result result = runSpec(spec);
                boolean pass = result.wasSuccessful() && result.getRunCount() > 0;
                System.out.println((pass ? "PASS " : "FAIL ") + spec
                    + " runs=" + result.getRunCount()
                    + " failures=" + result.getFailureCount());
                if (!pass) {
                    failures++;
                }
            } catch (Throwable error) {
                System.out.println("FAIL " + spec + " runs=0 failures=1 error="
                    + error.getClass().getSimpleName());
                failures++;
            }
        }
        System.exit(failures > 0 ? 1 : 0);
    }
}
