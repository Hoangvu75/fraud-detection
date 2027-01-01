package fraud;

import java.io.IOException;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import org.apache.flink.api.common.RuntimeExecutionMode;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.hadoop.conf.Configuration;
import org.apache.iceberg.DataOperations;
import org.apache.iceberg.ExpireSnapshots;
import org.apache.iceberg.Snapshot;
import org.apache.iceberg.SnapshotSummary;
import org.apache.iceberg.Table;
import org.apache.iceberg.aws.glue.GlueCatalog;
import org.apache.iceberg.aws.s3.S3FileIO;
import org.apache.iceberg.catalog.TableIdentifier;
import org.apache.iceberg.flink.CatalogLoader;
import org.apache.iceberg.flink.TableLoader;
import org.apache.iceberg.flink.maintenance.api.RewriteDataFiles;
import org.apache.iceberg.flink.maintenance.api.TableMaintenance;
import org.apache.iceberg.flink.maintenance.operator.TableChange;
import org.apache.iceberg.util.SnapshotUtil;

public final class Compact {
  static final long TARGET = 128L * 1024 * 1024;
  private static final long SMALL = TARGET * 3 / 4;

  private Compact() {}

  public static void main(String[] args) {
    try {
      if (args.length != 1) {
        throw new IllegalArgumentException("usage: fraud.Compact <table>");
      }
      CatalogLoader catalog =
          CatalogLoader.custom(
              "lake",
              properties(System.getenv()),
              new Configuration(false),
              GlueCatalog.class.getName());
      try (TableLoader loader = TableLoader.fromCatalog(catalog, TableIdentifier.parse(args[0]))) {
        loader.open();
        long cutoff = Instant.now().minus(Duration.ofDays(7)).toEpochMilli();
        // Keep 100 snapshots so Flink can find its last commit after weeks offline and avoid duplicate rows.
        compact(loader.loadTable(), loader, cutoff, 100);
      }
    } catch (Throwable error) {
      error.printStackTrace();
      System.exit(1);
    }
    System.exit(0);
  }

  static Map<String, String> properties(Map<String, String> environment) {
    String warehouse = required(environment, "WAREHOUSE");
    String endpoint = required(environment, "AWS_ENDPOINT_URL");
    return Map.of(
        "warehouse", warehouse,
        "io-impl", S3FileIO.class.getName(),
        "s3.endpoint", endpoint,
        "glue.endpoint", endpoint,
        "s3.path-style-access", "true",
        "client.region", "us-east-1");
  }

  private static String required(Map<String, String> environment, String name) {
    String value = environment.get(name);
    if (value == null || value.isBlank()) {
      throw new IllegalArgumentException("missing " + name);
    }
    return value;
  }

  static void compact(Table table, TableLoader loader, long cutoff, int keep) throws Exception {
    table.refresh();
    print("before", table);
    // An Airflow retry must not expire the recovery snapshots of a failed row check.
    checkMerge(table, null);
    if (needsMerge(table)) {
      long start = table.currentSnapshot().snapshotId();
      merge(loader);
      table.refresh();
      checkMerge(table, start);
    }
    table.expireSnapshots()
        .expireOlderThan(cutoff)
        .retainLast(keep)
        .cleanupLevel(ExpireSnapshots.CleanupLevel.ALL)
        .commit();
    table.refresh();
    print("after", table);
  }

  private static boolean needsMerge(Table table) throws IOException {
    int small = 0;
    try (var files = table.newScan().planFiles()) {
      for (var task : files) {
        if (task.length() < SMALL && ++small == 2) {
          return true;
        }
      }
    }
    return false;
  }

  private static void merge(TableLoader loader) throws Exception {
    try (var environment = StreamExecutionEnvironment.createLocalEnvironment(1)) {
      environment.setRuntimeMode(RuntimeExecutionMode.BATCH);
      // A bounded change stream lets the job finish after one maintenance pass.
      var change = TableChange.builder().commitCount(1).build();
      TableMaintenance.forChangeStream(environment.fromData(change), loader)
          .parallelism(1)
          .add(
              RewriteDataFiles.builder()
                  .scheduleOnCommitCount(1)
                  .targetFileSizeBytes(TARGET)
                  .minFileSizeBytes(SMALL)
                  .maxFileSizeBytes(Long.MAX_VALUE)
                  .minInputFiles(2))
          .append();
      environment.execute("Compact Iceberg files");
    }
  }

  static void checkMerge(Table table, Long start) {
    // A Flink append can already be the current snapshot when the rewrite finishes.
    for (Snapshot snapshot : SnapshotUtil.currentAncestors(table)) {
      if (start != null && snapshot.snapshotId() == start) {
        break;
      }
      if (DataOperations.REPLACE.equals(snapshot.operation())) {
        checkRows(snapshot.summary());
        return;
      }
    }
    if (start != null) {
      throw new IllegalStateException("No rewrite snapshot for " + table.name() + " after " + start);
    }
  }

  static void checkRows(Map<String, String> summary) {
    String added = summary.get(SnapshotSummary.ADDED_RECORDS_PROP);
    String deleted = summary.get(SnapshotSummary.DELETED_RECORDS_PROP);
    if (added == null || deleted == null || Long.parseLong(added) != Long.parseLong(deleted)) {
      throw new IllegalStateException("Rewrite added " + added + " rows and deleted " + deleted);
    }
  }

  private static void print(String stage, Table table) {
    Snapshot snapshot = table.currentSnapshot();
    Map<String, String> summary = snapshot == null ? Map.of() : snapshot.summary();
    System.out.printf(
        "%s table=%s data-files=%s rows=%s snapshots=%d%n",
        stage,
        table.name(),
        summary.getOrDefault(SnapshotSummary.TOTAL_DATA_FILES_PROP, "0"),
        summary.getOrDefault(SnapshotSummary.TOTAL_RECORDS_PROP, "0"),
        table.history().size());
  }
}
