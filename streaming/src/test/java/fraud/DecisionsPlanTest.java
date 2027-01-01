package fraud;

import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.table.api.bridge.java.StreamTableEnvironment;
import org.junit.jupiter.api.Test;

class DecisionsPlanTest {
  @Test
  void decisionsPlanCopiesBothTables() {
    StreamTableEnvironment tables =
        StreamTableEnvironment.create(StreamExecutionEnvironment.getExecutionEnvironment());
    tables.executeSql("CREATE CATALOG lake WITH ('type' = 'generic_in_memory')");
    tables.executeSql("CREATE DATABASE lake.fraud");
    tables.executeSql(
        "CREATE TABLE lake.fraud.decisions (payment_id STRING, card_id STRING,"
            + " decided_at TIMESTAMP_LTZ(6), answer STRING, decided_by STRING, why_rule STRING,"
            + " payments_now BIGINT, amount_now BIGINT, amount BIGINT, points DOUBLE,"
            + " model_version STRING, ask_above DOUBLE, block_above DOUBLE, total_ms BIGINT,"
            + " ask_one_in INT, times_usual DOUBLE, known_shop INT)"
            + " WITH ('connector' = 'blackhole')");
    tables.executeSql(
        "CREATE TABLE lake.fraud.confirmations (payment_id STRING, card_id STRING,"
            + " confirmed BOOLEAN, answered_at TIMESTAMP_LTZ(6))"
            + " WITH ('connector' = 'blackhole')");

    String text = SqlFile.replace(SqlFile.read("decisions.sql"), Map.of("KAFKA", "kafka:9092"));

    String plan = null;
    for (String statement : SqlFile.split(text)) {
      if (statement.startsWith("EXECUTE STATEMENT SET")) {
        plan = tables.explainSql(statement);
      } else if (!statement.startsWith("SET")) {
        tables.executeSql(statement);
      }
    }

    assertNotNull(plan);
    String run = plan.substring(plan.indexOf("== Optimized Execution Plan =="));
    assertTrue(run.contains("lake.fraud.decisions"), run);
    assertTrue(run.contains("ask_one_in"), run);
    assertTrue(run.contains("times_usual"), run);
    assertTrue(run.contains("known_shop"), run);
    assertTrue(run.contains("lake.fraud.confirmations"), run);
  }
}
