// Shared steps for the ui/, router/, vllm/ and k8s/monitoring/ Jenkinsfiles.
// Usage: ci = load 'jenkins/common.groovy' (runs from the repo root; needs docker, kubectl and minikube).

// True on a manual or first build, after a build that did not succeed (its changes are not live yet),
// or when a commit touched one of the path prefixes.
boolean changed(List<String> prefixes) {
    def manual = currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')
    def files = currentBuild.changeSets.collectMany { cs ->
        cs.items.collectMany { it.affectedPaths as List }
    }
    def retry = currentBuild.previousBuild && currentBuild.previousBuild.result != 'SUCCESS'
    def result = manual || retry || files.isEmpty() || files.any { f -> prefixes.any { p -> f.startsWith(p) } }
    echo "Changed (${prefixes.join(', ')}): ${result}"
    return result
}

// Only real errors (syntax, undefined names, unused imports), not style.
void ruff(String path) {
    sh "docker run --rm -v \"\$PWD/${path}:/src:ro\" ghcr.io/astral-sh/ruff:0.17.6 check --no-cache --select E9,F /src"
}

// Leak tests: gateway and UI agent against mock vLLMs (no GPU). Each pipeline passes its own Compose project
// name, so two pipelines can run them at the same time. CHAT_LOG_RAW=false: full (unmasked) prompts are
// logged only when the tests are run by hand from the command line.
void leakTests(String project) {
    def compose = "CHAT_LOG_RAW=false docker compose -p ${project} -f router/tests/compose.yml"
    try {
        sh "${compose} up --build --abort-on-container-exit --exit-code-from tests"
    } finally {
        sh "${compose} down -v --remove-orphans || true"
    }
}

// Streams the image into minikube's Docker. `minikube image load` keeps all of it in memory (over 1 GB).
void loadImage(String image) {
    sh """
        docker save ${image} | docker exec -i minikube docker load
        docker exec minikube docker image inspect ${image} >/dev/null
    """
}

// Applies manifests in order (shell globs allowed); list the namespace first.
// secret.yml holds placeholders, so it is only applied when the secret does not exist yet.
// With image and tag set, "image: <image>:latest" is applied as <image>:<tag>: one rollout per
// build, and a previous revision to roll back to.
void applyManifests(String files, String image = '', String tag = '') {
    def edit = image ? "s|image: ${image}:latest|image: ${image}:${tag}|" : ''
    sh """
        set -eu
        for f in ${files}; do
            case "\$f" in
                */secret.yml)
                    if kubectl get -f "\$f" >/dev/null 2>&1; then
                        echo "\$f: secret exists, keeping its values"
                        continue
                    fi ;;
            esac
            sed '${edit}' "\$f" | kubectl apply -f -
        done
    """
}

void waitForRollout(String namespace, String deployment, String timeout) {
    sh "kubectl -n ${namespace} rollout status deployment/${deployment} --timeout=${timeout}"
}

void waitForHttp(String url) {
    sh """
        for i in \$(seq 1 15); do
            curl -fsS -m 5 -o /dev/null "${url}" && exit 0
            sleep 4
        done
        echo "Health check failed: ${url}" >&2
        exit 1
    """
}

// Runs body; if it fails after changing the deployment, goes back to the revision that was live before.
void withRollback(String namespace, String deployment, Closure body) {
    def before = revision(namespace, deployment)
    try {
        body()
    } catch (err) {
        if (before && revision(namespace, deployment) != before) {
            echo "Rolling ${deployment} back to revision ${before}"
            sh "kubectl -n ${namespace} rollout undo deployment/${deployment} --to-revision=${before} || true"
        }
        throw err
    }
}

String revision(String namespace, String deployment) {
    return sh(returnStdout: true, script: "kubectl -n ${namespace} get deployment ${deployment} --ignore-not-found " +
        "-o jsonpath='{.metadata.annotations.deployment\\.kubernetes\\.io/revision}'").trim()
}

return this
