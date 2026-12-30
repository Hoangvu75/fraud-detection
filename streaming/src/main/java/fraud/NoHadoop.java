package fraud;

import org.apache.hadoop.conf.Configuration;

/**
 * Replaces Flink's HadoopUtils inside Iceberg. Flink loads that class itself and does not see the Hadoop
 * classes of this JAR, so Iceberg could not open its catalog. pom.xml redirects the calls to here.
 */
public final class NoHadoop {
  private NoHadoop() {}

  public static Configuration getHadoopConfiguration(
      org.apache.flink.configuration.Configuration flink) {
    return new Configuration(false);
  }
}
