package fraud;

import java.util.Arrays;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.table.api.bridge.java.StreamTableEnvironment;

public final class RunSql {
  private static final Pattern SET =
      Pattern.compile("(?i)^SET\\s+'([^']+)'\\s*=\\s*'([^']*)'$");

  private RunSql() {}

  public static void main(String[] args) throws Exception {
    if (args.length < 2) {
      throw new IllegalArgumentException("usage: <streaming|batch> <sql file> [<sql file> ...]");
    }
    String mode = args[0];
    if (!mode.equals("streaming") && !mode.equals("batch")) {
      throw new IllegalArgumentException("mode must be streaming or batch");
    }

    String joined =
        Arrays.stream(args).skip(1).map(SqlFile::read).collect(Collectors.joining("\n"));
    String text = SqlFile.replace(joined, System.getenv());

    StreamExecutionEnvironment environment = StreamExecutionEnvironment.getExecutionEnvironment();
    if (mode.equals("batch")) {
      environment.setRuntimeMode(RuntimeExecutionMode.BATCH);
    } else {
      environment.setRuntimeMode(RuntimeExecutionMode.STREAMING);
    }
    StreamTableEnvironment tables = StreamTableEnvironment.create(environment);

    for (String statement : SqlFile.split(text)) {
      Matcher set = SET.matcher(statement);
      if (set.matches()) {
        // Flink executeSql rejects SET, so the runner writes the value into the table configuration.
        tables.getConfig().set(set.group(1), set.group(2));
        continue;
      }
      tables.executeSql(statement);
    }
  }
}
