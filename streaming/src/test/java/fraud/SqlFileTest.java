package fraud;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.Properties;
import org.junit.jupiter.api.Test;

class SqlFileTest {
  @Test
  void missingNameListsEveryName() {
    Properties properties = new Properties();
    properties.setProperty("KAFKA", "kafka:9092");
    IllegalArgumentException error =
        assertThrows(
            IllegalArgumentException.class,
            () -> SqlFile.replace("FROM ${KAFKA} TO ${WAREHOUSE} AT ${AWS} AND ${WAREHOUSE}", properties));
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
  void readLoadsTheSqlResource() {
    assertTrue(SqlFile.read("card_1h.sql").contains("card_1h"));
  }
}
