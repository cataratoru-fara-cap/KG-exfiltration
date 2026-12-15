# Apache Jena Fuseki 5.1.0 (TDB2), the version upstream runs on the compute machine
# (stain/jena-fuseki:5.1.0). Not a later 5.x or 6: the
# MemeAtlas graph is RDF-star (<< s p o >> in N-Triples), which later Jena
# versions replaced with RDF 1.2 triple terms and no longer parse.
FROM eclipse-temurin:21-jre

ARG JENA_VERSION=5.1.0
ARG JENA_SHA512=50d33937092e8120d57f503b6e96ef988894602aa060ff945ec3aecf0349b0b22250e158bb379d0300589653dc9d6f3e6eb2b9790b5125144108dd6f19dc41e6

RUN set -eux; \
    apt-get update; apt-get install -y --no-install-recommends curl gettext-base; rm -rf /var/lib/apt/lists/*; \
    curl -fsSL -o /tmp/fuseki.tgz \
      "https://archive.apache.org/dist/jena/binaries/apache-jena-fuseki-${JENA_VERSION}.tar.gz"; \
    echo "${JENA_SHA512}  /tmp/fuseki.tgz" | sha512sum -c -; \
    mkdir -p /opt/fuseki; tar xzf /tmp/fuseki.tgz -C /opt/fuseki --strip-components=1; rm /tmp/fuseki.tgz; \
    # The SPARQL query validator ships in the jar but 5.1.0's web.xml does not
    # map it: the portal uses it to report the line and column of a syntax error.
    sed -i 's|</web-app>|  <servlet><servlet-name>ValidateQuery</servlet-name><servlet-class>org.apache.jena.fuseki.validation.QueryValidator</servlet-class></servlet>\n  <servlet-mapping><servlet-name>ValidateQuery</servlet-name><url-pattern>/$/validate/query</url-pattern></servlet-mapping>\n</web-app>|' /opt/fuseki/webapp/WEB-INF/web.xml; \
    grep -q ValidateQuery /opt/fuseki/webapp/WEB-INF/web.xml; \
    useradd -r -u 9008 fuseki; mkdir -p /fuseki/databases; chown -R fuseki /fuseki

COPY config.ttl.tmpl shiro.ini.tmpl /opt/fuseki/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

USER fuseki
ENV JVM_ARGS="-Xmx2g" \
    FUSEKI_HOME=/opt/fuseki \
    FUSEKI_BASE=/fuseki/run
WORKDIR /fuseki
EXPOSE 3030
VOLUME /fuseki
ENTRYPOINT ["/entrypoint.sh"]
