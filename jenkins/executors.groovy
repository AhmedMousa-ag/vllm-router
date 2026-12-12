// Runs when Jenkins starts. One build at a time: the laptop also runs both models, and several
// builds at once have used up its memory.
import jenkins.model.Jenkins

Jenkins.get().numExecutors = 1
