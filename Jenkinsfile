
pipeline {
    agent {
        label 'match-entries-agent'
    }

    environment {
        DOCKER_IMAGE = 'veereshharihar/match-entries'
        DOCKER_TAG = "${BUILD_NUMBER}"
    }

    stages {

        stage('Checkout') {
            steps {
                git branch: 'main',
                    url: 'https://github.com/veereshharihar9731/Match_Entries.git'
            }
        }

        stage('Build Docker Image') {
            steps {
                sh '''
                    docker build -t ${DOCKER_IMAGE}:${DOCKER_TAG} .
                    docker tag ${DOCKER_IMAGE}:${DOCKER_TAG} ${DOCKER_IMAGE}:latest
                '''
            }
        }

        stage('Verify Docker Image') {
            steps {
                sh '''
                    docker images ${DOCKER_IMAGE}
                    docker image inspect ${DOCKER_IMAGE}:${DOCKER_TAG}
                '''
            }
        }

        stage('Login to Docker Hub') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: 'dockerhub-credentials',
                    usernameVariable: 'DOCKER_USER',
                    passwordVariable: 'DOCKER_PASS'
                )]) {
                    sh '''
                        echo "$DOCKER_PASS" | docker login \
                            --username "$DOCKER_USER" \
                            --password-stdin
                    '''
                }
            }
        }

        stage('Push Docker Image') {
            steps {
                sh '''
                    docker push ${DOCKER_IMAGE}:${DOCKER_TAG}
                    docker push ${DOCKER_IMAGE}:latest
                '''
            }
        }

        stage('Deploy to Ubuntu') {
            steps {
                sh '''
                    ssh -i /home/jenkins/.ssh/match_entries_deploy \
                        -o BatchMode=yes \
                        -o StrictHostKeyChecking=yes \
                        -o UserKnownHostsFile=/home/jenkins/.ssh/known_hosts \
                        jenkins-deploy@192.168.0.239 \
                        "NEW_IMAGE=${DOCKER_IMAGE}:${DOCKER_TAG} sh -s" <<'REMOTE'

                    set -eu

                    CONTAINER="match-entries-app"

                    OLD_IMAGE=$(docker inspect --format='{{.Config.Image}}' "$CONTAINER")

                    echo "Previous image: $OLD_IMAGE"
                    echo "New image: $NEW_IMAGE"

                    docker pull "$NEW_IMAGE"

                    rollback() {
                        echo "Deployment failed. Restoring previous version..."

                        docker rm -f "$CONTAINER" >/dev/null 2>&1 || true

                        if ! docker run -d \
                            --name "$CONTAINER" \
                            --restart unless-stopped \
                            -p 5001:5000 \
                            -v match-entries-data:/data \
                            -v match-entries-uploads:/app/static/uploads \
                            "$OLD_IMAGE"; then

                            echo "CRITICAL: Rollback container could not start."
                            exit 1
                        fi

                        attempt=1

                        while [ "$attempt" -le 18 ]; do

                            if docker exec "$CONTAINER" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/', timeout=3)" >/dev/null 2>&1; then
                                STATUS="healthy"
                            else
                                STATUS="starting"
                            fi

                            echo "Rollback health: $STATUS"

                            if [ "$STATUS" = "healthy" ]; then
                                echo "Previous version successfully restored."
                                return 0
                            fi

                            sleep 5
                            attempt=$((attempt + 1))
                        done

                        echo "CRITICAL: Previous version did not become healthy."
                        docker logs "$CONTAINER" || true
                        exit 1
                    }

                    docker stop "$CONTAINER"
                    docker rm "$CONTAINER"

                    if ! docker run -d \
                        --name "$CONTAINER" \
                        --restart unless-stopped \
                        -p 5001:5000 \
                        -v match-entries-data:/data \
                        -v match-entries-uploads:/app/static/uploads \
                        "$NEW_IMAGE"; then

                        echo "New container failed to start."
                        rollback
                        exit 1
                    fi

                    attempt=1

                    while [ "$attempt" -le 18 ]; do

                        STATUS=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)

                        echo "New deployment health: $STATUS"

                        if [ "$STATUS" = "healthy" ]; then
                            echo "New deployment is healthy!"
                            exit 0
                        fi

                        if [ "$STATUS" = "unhealthy" ]; then
                            break
                        fi

                        sleep 5
                        attempt=$((attempt + 1))
                    done

                    echo "New deployment failed its health check."
                    docker logs "$CONTAINER" || true

                    rollback
                    exit 1

                    REMOTE
                '''
            }
        }
    }

    post {
        success {
            echo 'Match Entries successfully built, pushed, and deployed to Ubuntu!'
        }

        failure {
            echo 'Match Entries pipeline failed. Check Jenkins logs.'
        }

        always {
            sh 'docker logout || true'
        }
    }
}
