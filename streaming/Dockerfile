FROM flink:2.2.2-java17@sha256:36fe5bded1ee1c0c7dfa9e3083ed5fbdab1cae795072516305514831b9be4500

# Checkpoints go to S3, and that plugin only loads from the plugins directory.
RUN mkdir -p /opt/flink/plugins/s3-fs-presto \
    && cp /opt/flink/opt/flink-s3-fs-presto-*.jar /opt/flink/plugins/s3-fs-presto/

COPY target/streaming.jar /opt/flink/usrlib/streaming.jar
COPY --chmod=755 compact /opt/flink/bin/compact

USER flink
