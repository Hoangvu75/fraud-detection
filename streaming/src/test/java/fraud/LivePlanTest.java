package fraud;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;

import java.util.Map;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.table.api.bridge.java.StreamTableEnvironment;
import org.junit.jupiter.api.Test;

class LivePlanTest {
  @Test
  void livePlanComputesTheWindowOnce() {
    StreamTableEnvironment tables =
        StreamTableEnvironment.create(StreamExecutionEnvironment.getExecutionEnvironment());
    tables.executeSql("CREATE CATALOG lake WITH ('type' = 'generic_in_memory')");
    tables.executeSql("CREATE DATABASE lake.fraud");
    tables.executeSql(
        "CREATE TABLE lake.fraud.payments (payment_id STRING, card_id STRING, shop_id STRING,"
            + " amount BIGINT, paid_at TIMESTAMP_LTZ(6)) WITH ('connector' = 'blackhole')");
    tables.executeSql(
        "CREATE TABLE lake.fraud.complaints (payment_id STRING, reported_at TIMESTAMP_LTZ(6))"
            + " WITH ('connector' = 'blackhole')");
    tables.executeSql(
        "CREATE TABLE lake.fraud.card_1h (payment_id STRING, card_id STRING,"
            + " paid_at TIMESTAMP_LTZ(6), payments_1h BIGINT, amount_1h BIGINT)"
            + " WITH ('connector' = 'blackhole')");

    String text =
        SqlFile.replace(
            SqlFile.read("live_in.sql")
                + "\n"
                + SqlFile.read("card_1h.sql")
                + "\n"
                + SqlFile.read("live_out.sql"),
            Map.of("KAFKA", "kafka:9092", "LAKE_FROM", "0"));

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
    assertEquals(1, run.split("OverAggregate", -1).length - 1, run);
  }
}
