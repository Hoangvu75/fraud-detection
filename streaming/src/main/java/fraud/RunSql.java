package fraud;

import com.amazonaws.services.kinesisanalytics.runtime.KinesisAnalyticsRuntime;
import java.util.Map;
import java.util.Properties;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.table.api.bridge.java.StreamTableEnvironment;

public final class RunSql {
  private static final Pattern SET =
      Pattern.compile("(?i)^SET\\s+'([^']+)'\\s*=\\s*'([^']*)'$");

  private RunSql() {}

  public static void main(String[] args) throws Exception {
    Properties job = jobProperties();
    String sqlName = required(job, "sql");
    String mode = required(job, "mode");
    if (!mode.equals("streaming") && !mode.equals("batch")) {
      throw new IllegalArgumentException("mode must be streaming or batch");
    }

    String text = SqlFile.replace(SqlFile.read(sqlName), job);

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

  private static Properties jobProperties() throws Exception {
    Map<String, Properties> groups = KinesisAnalyticsRuntime.getApplicationProperties();
    Properties job = groups.get("job");
    if (job == null) {
      throw new IllegalArgumentException("missing property group job");
    }
    return job;
  }

  private static String required(Properties job, String name) {
    String value = job.getProperty(name);
    if (value == null) {
      throw new IllegalArgumentException("missing property " + name);
    }
    return value;
  }
}
