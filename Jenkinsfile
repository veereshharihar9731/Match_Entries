
pipeline {
    agent {
        label 'match-entries-agent'
    }

    environment {
        DOCKER_IMAGE = 'veereshharihar/match-entries'
        DOCKER_TAG = "${BUILD_NUMBER}"

        AWS_HOST = '32.236.188.255'
        LOCAL_HOST = '192.168.0.239'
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

        stage('Deploy to Local Ubuntu') {
            steps {
                sh '''
                    ssh -i /home/jenkins/.ssh/match_entries_deploy \
                        -o BatchMode=yes \
                        -o StrictHostKeyChecking=yes \
                        -o UserKnownHostsFile=/home/jenkins/.ssh/known_hosts \
                        jenkins-deploy@${LOCAL_HOST} \
                        "NEW_IMAGE=${DOCKER_IMAGE}:${DOCKER_TAG} sh -s" <<'REMOTE'

                    set -eu

                    CONTAINER="match-entries-app"

                    OLD_IMAGE=$(docker inspect --format='{{.Config.Image}}' "$CONTAINER")

                    echo "Previous local image: $OLD_IMAGE"
                    echo "New image: $NEW_IMAGE"

                    docker pull "$NEW_IMAGE"

                    rollback() {
                        echo "Restoring previous local version..."

                        docker rm -f "$CONTAINER" >/dev/null 2>&1 || true

                        docker run -d \
                            --name "$CONTAINER" \
                            --restart unless-stopped \
                            -p 5001:5000 \
                            -v match-entries-data:/data \
                            -v match-entries-uploads:/app/static/uploads \
                            "$OLD_IMAGE" || exit 1

                        attempt=1

                        while [ "$attempt" -le 18 ]; do
                            STATUS=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)

                            echo "Local rollback health: $STATUS"

                            if [ "$STATUS" = "healthy" ]; then
                                echo "Previous local version restored."
                                return 0
                            fi

                            sleep 5
                            attempt=$((attempt + 1))
                        done

                        docker logs "$CONTAINER" || true
                        echo "CRITICAL: Local rollback failed."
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

                        rollback
                        exit 1
                    fi

                    attempt=1

                    while [ "$attempt" -le 18 ]; do
                        STATUS=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)

                        echo "Local deployment health: $STATUS"

                        if [ "$STATUS" = "healthy" ]; then
                            echo "Local Ubuntu deployment successful!"
                            exit 0
                        fi

                        if [ "$STATUS" = "unhealthy" ]; then
                            break
                        fi

                        sleep 5
                        attempt=$((attempt + 1))
                    done

                    docker logs "$CONTAINER" || true
                    rollback
                    exit 1

                    REMOTE
                '''
            }
        }

        stage('Deploy to AWS EC2') {
            steps {
                withCredentials([sshUserPrivateKey(
                    credentialsId: 'match-entries-aws-ssh',
                    keyFileVariable: 'SSH_KEY',
                    usernameVariable: 'SSH_USER'
                )]) {
                    sh '''
                        ssh -i "$SSH_KEY" \
                            -o BatchMode=yes \
                            -o StrictHostKeyChecking=accept-new \
                            -o ConnectTimeout=15 \
                            "$SSH_USER@$AWS_HOST" \
                            "NEW_IMAGE=${DOCKER_IMAGE}:${DOCKER_TAG} sh -s" <<'REMOTE'

                        set -eu

                        CONTAINER="match-entries-app"

                        OLD_IMAGE=$(docker inspect --format='{{.Config.Image}}' "$CONTAINER")

                        echo "Previous AWS image: $OLD_IMAGE"
                        echo "New image: $NEW_IMAGE"

                        docker pull "$NEW_IMAGE"

                        rollback() {
                            echo "Restoring previous AWS version..."

                            docker rm -f "$CONTAINER" >/dev/null 2>&1 || true

                            docker run -d \
                                --name "$CONTAINER" \
                                --restart unless-stopped \
                                -p 127.0.0.1:5000:5000 \
                                -v match-entries-data:/data \
                                -v match-entries-uploads:/app/static/uploads \
                                "$OLD_IMAGE" || exit 1

                            attempt=1

                            while [ "$attempt" -le 18 ]; do
                                STATUS=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)

                                echo "AWS rollback health: $STATUS"

                                if [ "$STATUS" = "healthy" ]; then
                                    echo "Previous AWS version restored."
                                    return 0
                                fi

                                sleep 5
                                attempt=$((attempt + 1))
                            done

                            docker logs "$CONTAINER" || true
                            echo "CRITICAL: AWS rollback failed."
                            exit 1
                        }

                        docker stop "$CONTAINER"
                        docker rm "$CONTAINER"

                        if ! docker run -d \
                            --name "$CONTAINER" \
                            --restart unless-stopped \
                            -p 127.0.0.1:5000:5000 \
                            -v match-entries-data:/data \
                            -v match-entries-uploads:/app/static/uploads \
                            "$NEW_IMAGE"; then

                            rollback
                            exit 1
                        fi

                        attempt=1

                        while [ "$attempt" -le 18 ]; do
                            STATUS=$(docker inspect --format='{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)

                            echo "AWS deployment health: $STATUS"

                            if [ "$STATUS" = "healthy" ]; then
                                echo "AWS EC2 deployment successful!"
                                exit 0
                            fi

                            if [ "$STATUS" = "unhealthy" ]; then
                                break
                            fi

                            sleep 5
                            attempt=$((attempt + 1))
                        done

                        docker logs "$CONTAINER" || true
                        rollback
                        exit 1

                        REMOTE
                    '''
                }
            }
        }
    }

    post {
        success {
            echo 'Match Entries successfully deployed to Local Ubuntu and AWS EC2!'
        }

        failure {
            echo 'Deployment failed. Check Jenkins Console Output.'
        }

        always {
            sh 'docker logout || true'
        }
    }
}
