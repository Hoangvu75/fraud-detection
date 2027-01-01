package fraud;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class SqlFileTest {
  @Test
  void missingNameListsEveryName() {
    IllegalArgumentException error =
        assertThrows(
            IllegalArgumentException.class,
            () ->
                SqlFile.replace(
                    "FROM ${KAFKA} TO ${WAREHOUSE} AT ${AWS} AND ${WAREHOUSE}",
                    Map.of("KAFKA", "kafka:9092")));
    assertTrue(error.getMessage().contains("WAREHOUSE"));
    assertTrue(error.getMessage().contains("AWS"));
    assertFalse(error.getMessage().contains("KAFKA"));
  }

  @Test
  void commentLinesAreDropped() {
    List<String> statements = SqlFile.split("-- keep the count honest\nSELECT 1;\n  -- indented too\nSELECT 2;\n");
    assertEquals(List.of("SELECT 1", "SELECT 2"), statements);
  }

  @Test
  void beginEndStayOneStatement() {
    String text =
        """
        EXECUTE STATEMENT SET
        BEGIN
        INSERT INTO payments SELECT 1;
        INSERT INTO card_1h SELECT 2;
        END;
        """;
    List<String> statements = SqlFile.split(text);
    assertEquals(1, statements.size());
    assertTrue(statements.get(0).startsWith("EXECUTE STATEMENT SET"));
    assertTrue(statements.get(0).contains("INSERT INTO payments SELECT 1;"));
    assertTrue(statements.get(0).contains("INSERT INTO card_1h SELECT 2;"));
    assertTrue(statements.get(0).endsWith("END"));
  }

  @Test
  void semicolonInsideALineDoesNotEndTheStatement() {
    List<String> statements = SqlFile.split("SELECT ';' AS mark\nFROM payments;\n");
    assertEquals(List.of("SELECT ';' AS mark\nFROM payments"), statements);
  }

  @Test
  void readLoadsTheCountDefinition() {
    String sql = SqlFile.read("card_1h.sql");
    assertTrue(sql.contains("CREATE TEMPORARY VIEW card_1h_counts"));
    assertTrue(sql.contains("RANGE BETWEEN INTERVAL '1' HOUR PRECEDING AND CURRENT ROW"));
  }

  @Test
  void joinedLiveFilesKeepTheStatementSetTogether() {
    String text =
        SqlFile.read("lake.sql")
            + "\n"
            + SqlFile.read("live_in.sql")
            + "\n"
            + SqlFile.read("card_1h.sql")
            + "\n"
            + SqlFile.read("live_out.sql");
    List<String> statements = SqlFile.split(text);
    assertEquals(1, statements.stream().filter(s -> s.startsWith("EXECUTE STATEMENT SET")).count());
    assertTrue(statements.get(statements.size() - 1).startsWith("EXECUTE STATEMENT SET"));
    assertTrue(statements.get(statements.size() - 1).contains("INSERT INTO lake.fraud.complaints"));
  }

  @Test
  void joinedDecisionFilesKeepTheStatementSetTogether() {
    String text = SqlFile.read("lake.sql") + "\n" + SqlFile.read("decisions.sql");
    List<String> statements = SqlFile.split(text);
    assertEquals(8, statements.size());
    assertTrue(statements.get(0).startsWith("CREATE CATALOG lake"));
    assertTrue(statements.get(1).startsWith("CREATE TABLE IF NOT EXISTS lake.fraud.card_1h"));
    assertEquals("SET 'execution.checkpointing.interval' = '5 min'", statements.get(2));
    assertTrue(statements.get(3).startsWith("CREATE TABLE decisions"));
    assertTrue(statements.get(4).startsWith("CREATE TABLE confirmations"));
    assertTrue(statements.get(5).startsWith("CREATE TABLE IF NOT EXISTS lake.fraud.decisions"));
    assertTrue(statements.get(6).startsWith("CREATE TABLE IF NOT EXISTS lake.fraud.confirmations"));
    assertTrue(statements.get(7).startsWith("EXECUTE STATEMENT SET"));
    assertTrue(statements.get(7).contains("INSERT INTO lake.fraud.decisions"));
    assertTrue(statements.get(7).contains("INSERT INTO lake.fraud.confirmations"));
  }
}
