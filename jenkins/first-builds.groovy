// Runs when Jenkins starts. SCM polling compares GitHub with the commit of an earlier build, so a
// job that never checked out the code (new, or its first build failed before that) reports
// "No changes" forever. Start the first build of those jobs; polling takes over from there.
import hudson.model.CauseAction
import hudson.triggers.SCMTrigger
import jenkins.model.Jenkins
import org.jenkinsci.plugins.workflow.job.WorkflowJob

Jenkins.get().getAllItems(WorkflowJob).each { job ->
    // The build polling compares with.
    def last = job.lastSuccessfulBuild ?: job.lastCompletedBuild
    if (job.buildable && job.SCMTrigger && !last?.checkouts(null)) {
        println "first-builds: starting ${job.fullName}"
        job.scheduleBuild2(0, new CauseAction(new SCMTrigger.SCMTriggerCause('first build: nothing to compare with yet')))
    }
}
