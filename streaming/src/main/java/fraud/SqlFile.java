package fraud;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Properties;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class SqlFile {
  private static final Pattern PLACEHOLDER = Pattern.compile("\\$\\{([^}]+)\\}");

  private SqlFile() {}

  static String read(String name) {
    String path = "sql/" + name;
    try (InputStream input = SqlFile.class.getClassLoader().getResourceAsStream(path)) {
      if (input == null) {
        throw new IllegalArgumentException("missing SQL file " + name);
      }
      return new String(input.readAllBytes(), StandardCharsets.UTF_8);
    } catch (IOException error) {
      throw new UncheckedIOException(error);
    }
  }

  static String replace(String text, Properties properties) {
    Set<String> missing = new LinkedHashSet<>();
    Matcher matcher = PLACEHOLDER.matcher(text);
    StringBuilder replaced = new StringBuilder();
    while (matcher.find()) {
      String name = matcher.group(1);
      String value = properties.getProperty(name);
      if (value == null) {
        missing.add(name);
        matcher.appendReplacement(replaced, Matcher.quoteReplacement(matcher.group()));
      } else {
        matcher.appendReplacement(replaced, Matcher.quoteReplacement(value));
      }
    }
    matcher.appendTail(replaced);
    if (!missing.isEmpty()) {
      throw new IllegalArgumentException("missing properties: " + String.join(", ", missing));
    }
    return replaced.toString();
  }

  static List<String> split(String text) {
    List<String> statements = new ArrayList<>();
    StringBuilder current = new StringBuilder();
    boolean inBlock = false;
    for (String line : text.split("\\R", -1)) {
      if (line.stripLeading().startsWith("--")) {
        continue;
      }
      String trimmed = line.strip();
      if (trimmed.isEmpty() && current.isEmpty()) {
        continue;
      }
      if (!inBlock && trimmed.equals("BEGIN")) {
        inBlock = true;
      }
      if (!current.isEmpty()) {
        current.append('\n');
      }
      current.append(line);
      if (inBlock) {
        if (trimmed.equals("END;")) {
          inBlock = false;
          add(statements, current);
        }
      } else if (line.stripTrailing().endsWith(";")) {
        add(statements, current);
      }
    }
    if (inBlock) {
      throw new IllegalArgumentException("statement set is missing END;");
    }
    if (!current.toString().isBlank()) {
      throw new IllegalArgumentException("statement is missing a semicolon at the end of a line");
    }
    return statements;
  }

  private static void add(List<String> statements, StringBuilder current) {
    String statement = current.toString().strip();
    current.setLength(0);
    if (statement.endsWith(";")) {
      statement = statement.substring(0, statement.length() - 1).strip();
    }
    if (!statement.isEmpty()) {
      statements.add(statement);
    }
  }
}
