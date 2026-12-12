# Jenkins plus the tools the Jenkinsfiles call: docker (with buildx and compose), kubectl, minikube.
# Started by docker-compose.yml, which gives it the host's Docker socket and minikube profile.
# Keep the kubectl and minikube versions in step with the host's.
FROM docker:28.4.0-cli AS docker

FROM jenkins/jenkins:2.580.3-lts-jdk21

ARG KUBECTL_VERSION=v1.35.0
ARG MINIKUBE_VERSION=v1.38.0

USER root
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    kubectl="https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${arch}/kubectl"; \
    minikube="https://github.com/kubernetes/minikube/releases/download/${MINIKUBE_VERSION}/minikube-linux-${arch}"; \
    for url in "$kubectl" "$minikube"; do \
        name="$(basename "$url" "-linux-${arch}")"; \
        curl -fsSLo "/usr/local/bin/$name" "$url"; \
        echo "$(curl -fsSL "$url.sha256" | cut -d' ' -f1)  /usr/local/bin/$name" | sha256sum -c -; \
        chmod 755 "/usr/local/bin/$name"; \
    done
USER jenkins
# .override: replaces the copies in the jenkins-data volume on every start.
COPY executors.groovy /usr/share/jenkins/ref/init.groovy.d/executors.groovy.override
COPY first-builds.groovy /usr/share/jenkins/ref/init.groovy.d/first-builds.groovy.override
