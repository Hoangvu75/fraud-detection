package fraud;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.apache.hadoop.conf.Configuration;
import org.apache.iceberg.DataFile;
import org.apache.iceberg.DataFiles;
import org.apache.iceberg.Schema;
import org.apache.iceberg.Table;
import org.apache.iceberg.catalog.TableIdentifier;
import org.apache.iceberg.data.GenericFileWriterFactory;
import org.apache.iceberg.data.GenericRecord;
import org.apache.iceberg.data.IcebergGenerics;
import org.apache.iceberg.flink.TableLoader;
import org.apache.iceberg.hadoop.HadoopCatalog;
import org.apache.iceberg.io.OutputFileFactory;
import org.apache.iceberg.types.Types;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class CompactTest {
  private static final TableIdentifier NAME = TableIdentifier.parse("fraud.payments");
  private static final Schema SCHEMA =
      new Schema(Types.NestedField.required(1, "id", Types.IntegerType.get()));

  @Test
  void catalogUsesTheEmulatorForBothServices() {
    String endpoint = "http://floci:4566";
    String warehouse = "s3://fraud-lake/warehouse";
    var values = Map.of("WAREHOUSE", warehouse, "AWS_ENDPOINT_URL", endpoint);
    var properties = Compact.properties(values);
    assertEquals(warehouse, properties.get("warehouse"));
    assertEquals(endpoint, properties.get("glue.endpoint"));
    assertEquals(endpoint, properties.get("s3.endpoint"));
    assertEquals("true", properties.get("s3.path-style-access"));
    for (String name : values.keySet()) {
      var environment = new HashMap<>(values);
      environment.remove(name);
      var error = assertThrows(IllegalArgumentException.class, () -> Compact.properties(environment));
      assertTrue(error.getMessage().contains(name));
    }
  }

  @Test
  void bothRowCountsMustBePresentAndEqual() {
    Compact.checkRows(Map.of("added-records", "3", "deleted-records", "3"));
    assertThrows(IllegalStateException.class, () -> Compact.checkRows(Map.of()));
    assertThrows(IllegalStateException.class, () -> Compact.checkRows(Map.of("added-records", "3")));
    assertThrows(IllegalStateException.class, () -> Compact.checkRows(Map.of("deleted-records", "3")));
    assertThrows(
        IllegalStateException.class,
        () -> Compact.checkRows(Map.of("added-records", "2", "deleted-records", "3")));
  }

  @Test
  void mergesOnlySmallFilesAndKeepsRecentHistory(@TempDir Path folder) throws Exception {
    try (var catalog = new HadoopCatalog(new Configuration(), folder.toUri().toString())) {
      Table writer = catalog.createTable(NAME, SCHEMA);
      try (var loader = TableLoader.fromHadoopTable(writer.location())) {
        loader.open();
        Table table = loader.loadTable();
        Compact.compact(table, loader, 0, 2);
        assertNull(table.currentSnapshot());

        // Only the manifest needs to report a near-target size to exercise file selection.
        DataFile large =
            DataFiles.builder(writer.spec())
                .copy(file(writer, 1))
                .withFileSizeInBytes(Compact.TARGET - 1024)
                .build();
        writer.newAppend().appendFile(large).commit();
        DataFile small = file(writer, 2);
        writer.newAppend().appendFile(small).commit();
        Compact.compact(table, loader, 0, 2);
        assertEquals(2, table.history().size());

        writer.newAppend().appendFile(file(writer, 3)).commit();
        table = loader.loadTable();
        long cutoff = table.currentSnapshot().timestampMillis();
        writer.newAppend().appendFile(file(writer, 4)).commit();
        long start = writer.currentSnapshot().snapshotId();
        List<Integer> expected = rows(writer);
        Compact.compact(table, loader, cutoff, 2);
        assertEquals(expected, rows(table));
        assertEquals("2", table.currentSnapshot().summary().get("total-data-files"));
        assertEquals("3", table.currentSnapshot().summary().get("deleted-data-files"));
        assertEquals(3, table.history().size());
        assertTrue(table.io().newInputFile(small.location()).exists());

        long merged = table.currentSnapshot().snapshotId();
        Compact.compact(table, loader, Long.MAX_VALUE, 2);
        assertEquals(merged, table.currentSnapshot().snapshotId());
        assertEquals(2, table.history().size());
        assertEquals(start, table.history().get(0).snapshotId());

        writer.refresh();
        writer.newAppend().appendFile(file(writer, 5)).commit();
        Compact.checkMerge(writer, start);
        assertThrows(IllegalStateException.class, () -> Compact.checkMerge(writer, merged));
        Compact.compact(table, loader, Long.MAX_VALUE, 1);
        assertEquals(1, table.history().size());
        assertFalse(table.io().newInputFile(small.location()).exists());
        assertTrue(table.io().newInputFile(large.location()).exists());
        assertEquals(List.of(1, 2, 3, 4, 5), rows(table));
      }
    }
  }

  private static DataFile file(Table table, int id) throws IOException {
    var output = OutputFileFactory.builderFor(table, 0, id).build().newOutputFile();
    var factory = new GenericFileWriterFactory.Builder(table).build();
    var writer = factory.newDataWriter(output, table.spec(), null);
    try (writer) {
      var row = GenericRecord.create(table.schema());
      row.setField("id", id);
      writer.write(row);
    }
    return writer.toDataFile();
  }

  private static List<Integer> rows(Table table) throws IOException {
    var ids = new ArrayList<Integer>();
    try (var rows = IcebergGenerics.read(table).build()) {
      rows.forEach(row -> ids.add(row.get(0, Integer.class)));
    }
    return ids.stream().sorted().toList();
  }
}
