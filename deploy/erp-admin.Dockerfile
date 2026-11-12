FROM docker.m.daocloud.io/library/maven:3.9-eclipse-temurin-17 AS build
WORKDIR /src
COPY deploy/maven-settings.xml /root/.m2/settings.xml
COPY erp ./erp
RUN mvn -f erp/pom.xml -q -DskipTests package

FROM docker.m.daocloud.io/library/eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /src/erp/erp-admin/target/erp-admin-1.0.0.jar app.jar
RUN useradd --create-home --shell /usr/sbin/nologin erp
USER erp
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
