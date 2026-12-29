```groovy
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
                    docker images | grep match-entries
                    docker image inspect ${DOCKER_IMAGE}:${DOCKER_TAG}
                '''
            }
        }

        stage('Login to Docker Hub') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'dockerhub-credentials',
                        usernameVariable: 'DOCKERHUB_USERNAME',
                        passwordVariable: 'DOCKERHUB_PASSWORD'
                    )
                ]) {
                    sh '''
                        echo "$DOCKERHUB_PASSWORD" | docker login \
                            -u "$DOCKERHUB_USERNAME" --password-stdin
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

        stage('Deploy to Local Ubuntu') {
            steps {
                sh '''
                    ssh -i /home/jenkins/.ssh/match_entries_deploy \
                        -o BatchMode=yes \
                        -o StrictHostKeyChecking=yes \
                        -o UserKnownHostsFile=/home/jenkins/.ssh/known_hosts \
                        ${LOCAL_USER}@${LOCAL_HOST} \
                        "NEW_IMAGE=${DOCKER_IMAGE}:${DOCKER_TAG} CONTAINER=${LOCAL_CONTAINER} sh -s" <<'REMOTE'

                    set -eu

                    echo "Pulling new Docker image..."
                    docker pull "$NEW_IMAGE"

                    PREVIOUS_IMAGE=$(docker inspect \
                        --format '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || true)

                    echo "Previous image: $PREVIOUS_IMAGE"

                    echo "Stopping previous container..."
                    docker rm -f "$CONTAINER" 2>/dev/null || true

                    echo "Starting new application container..."

                    docker run -d \
                        --name "$CONTAINER" \
                        --restart unless-stopped \
                        -p 5001:5000 \
                        -v match-entries-data:/data \
                        -v match-entries-uploads:/app/static/uploads \
                        "$NEW_IMAGE"

                    echo "Checking application health..."

                    HEALTHY=false

                    for i in $(seq 1 18); do

                        STATUS=$(docker inspect \
                            --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
                            "$CONTAINER" 2>/dev/null || echo "missing")

                        echo "Local deployment health: $STATUS"

                        if [ "$STATUS" = "healthy" ]; then
                            HEALTHY=true
                            break
                        fi

                        if [ "$STATUS" = "unhealthy" ] || [ "$STATUS" = "missing" ]; then
                            break
                        fi

                        sleep 5
                    done

                    if [ "$HEALTHY" = "true" ]; then
                        echo "Local Ubuntu deployment successful!"
                    else
                        echo "Deployment failed. Starting rollback..."

                        docker logs --tail 50 "$CONTAINER" || true
                        docker rm -f "$CONTAINER" 2>/dev/null || true

                        if [ -n "$PREVIOUS_IMAGE" ]; then

                            docker run -d \
                                --name "$CONTAINER" \
                                --restart unless-stopped \
                                -p 5001:5000 \
                                -v match-entries-data:/data \
                                -v match-entries-uploads:/app/static/uploads \
                                "$PREVIOUS_IMAGE"

                            echo "Rollback started using $PREVIOUS_IMAGE"
                        else
                            echo "No previous image available for rollback."
                        fi

                        exit 1
                    fi

                    REMOTE
                '''
            }
        }
    }

    post {
        success {
            echo 'Match Entries pipeline completed successfully! Local Ubuntu deployment successful.'
        }

        failure {
            echo 'Match Entries pipeline failed. Please check the Jenkins console output.'
        }

        always {
            sh 'docker logout || true'
        }
    }
}
```