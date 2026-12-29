
pipeline {
    agent {
        label 'match-entries-agent'
    }

    environment {
        DOCKER_IMAGE = 'veereshharihar/match-entries'
        DOCKER_TAG = "${BUILD_NUMBER}"

        LOCAL_HOST = '192.168.0.239'
        LOCAL_USER = 'jenkins-deploy'
        LOCAL_CONTAINER = 'match-entries-app'

        SSH_KEY = '/home/jenkins/.ssh/match_entries_deploy'
        KNOWN_HOSTS = '/home/jenkins/.ssh/known_hosts'
    }

    stages {

        stage('Checkout') {
            steps {
                echo 'Checking out Match Entries source code...'

                git branch: 'main',
                    url: 'https://github.com/veereshharihar9731/Match_Entries.git'
            }
        }

        stage('Build Docker Image') {
            steps {
                echo 'Building Docker image...'

                sh '''
                    docker build \
                      -t "$DOCKER_IMAGE:$DOCKER_TAG" .
                '''
            }
        }

        stage('Verify Docker Image') {
            steps {
                echo 'Verifying Docker image...'

                sh '''
                    docker image inspect "$DOCKER_IMAGE:$DOCKER_TAG"
                '''
            }
        }

        stage('Login to Docker Hub') {
            steps {
                echo 'Logging in to Docker Hub...'

                withCredentials([
                    usernamePassword(
                        credentialsId: 'dockerhub-credentials',
                        usernameVariable: 'DOCKERHUB_USERNAME',
                        passwordVariable: 'DOCKERHUB_PASSWORD'
                    )
                ]) {
                    sh '''
                        echo "$DOCKERHUB_PASSWORD" | \
                        docker login \
                          --username "$DOCKERHUB_USERNAME" \
                          --password-stdin
                    '''
                }
            }
        }

        stage('Push Docker Image') {
            steps {
                echo 'Pushing Docker image to Docker Hub...'

                sh '''
                    docker push "$DOCKER_IMAGE:$DOCKER_TAG"
                '''
            }
        }

        stage('Deploy to Local Ubuntu') {
            steps {
                echo 'Deploying Match Entries to local Ubuntu...'

                sh '''
                    ssh -i "$SSH_KEY" \
                      -o StrictHostKeyChecking=yes \
                      -o UserKnownHostsFile="$KNOWN_HOSTS" \
                      "$LOCAL_USER@$LOCAL_HOST" \
                      "CONTAINER='$LOCAL_CONTAINER' NEW_IMAGE='$DOCKER_IMAGE:$DOCKER_TAG' bash -s" <<'REMOTE'

                    set -Eeuo pipefail

                    echo "Starting deployment..."

                    CONTAINER="$CONTAINER"
                    NEW_IMAGE="$NEW_IMAGE"

                    echo "New image: $NEW_IMAGE"

                    # Get the currently deployed image for rollback.
                    PREVIOUS_IMAGE=$(docker inspect \
                      --format '{{.Config.Image}}' \
                      "$CONTAINER" 2>/dev/null || true)

                    echo "Previous image: ${PREVIOUS_IMAGE:-None}"

                    # Pull the new image before stopping the existing app.
                    echo "Pulling new image..."
                    docker pull "$NEW_IMAGE"

                    # Remove the existing container if it exists.
                    echo "Stopping previous container..."
                    docker stop "$CONTAINER" 2>/dev/null || true

                    echo "Removing previous container..."
                    docker rm -f "$CONTAINER" 2>/dev/null || true

                    # Function to start the application.
                    start_container() {
                        docker run -d \
                          --name "$CONTAINER" \
                          --restart unless-stopped \
                          -p 5001:5000 \
                          -v match-entries-data:/data \
                          -v match-entries-uploads:/app/static/uploads \
                          "$1"
                    }

                    # Start the new application.
                    echo "Starting new application container..."

                    if ! start_container "$NEW_IMAGE"; then
                        echo "New container failed to start."

                        if [ -n "$PREVIOUS_IMAGE" ]; then
                            echo "Rolling back to previous image..."
                            docker rm -f "$CONTAINER" 2>/dev/null || true
                            start_container "$PREVIOUS_IMAGE"
                        fi

                        exit 1
                    fi

                    # Wait for the health check.
                    echo "Checking application health..."

                    HEALTH_STATUS="starting"

                    for i in $(seq 1 18); do
                        HEALTH_STATUS=$(docker inspect \
                          --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
                          "$CONTAINER" 2>/dev/null || echo "not-found")

                        echo "Health status: $HEALTH_STATUS"

                        if [ "$HEALTH_STATUS" = "healthy" ]; then
                            break
                        fi

                        if [ "$HEALTH_STATUS" = "unhealthy" ] || \
                           [ "$HEALTH_STATUS" = "exited" ] || \
                           [ "$HEALTH_STATUS" = "dead" ] || \
                           [ "$HEALTH_STATUS" = "not-found" ]; then
                            break
                        fi

                        sleep 5
                    done

                    # Roll back if the new application is not healthy.
                    if [ "$HEALTH_STATUS" != "healthy" ]; then
                        echo "New application failed health check."

                        docker rm -f "$CONTAINER" 2>/dev/null || true

                        if [ -n "$PREVIOUS_IMAGE" ]; then
                            echo "Rolling back to $PREVIOUS_IMAGE..."
                            start_container "$PREVIOUS_IMAGE"
                        else
                            echo "No previous image available for rollback."
                        fi

                        exit 1
                    fi

                    echo "Deployment successful!"
                    docker ps --filter "name=$CONTAINER"

                    REMOTE
                '''
            }
        }
    }

    post {
        success {
            echo 'Match Entries pipeline completed successfully!'
        }

        failure {
            echo 'Match Entries pipeline failed. Check the console output.'
        }

        always {
            sh 'docker logout || true'
        }
    }
}
