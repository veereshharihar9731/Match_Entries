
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
                "docker pull ${DOCKER_IMAGE}:${DOCKER_TAG} &&
                 docker stop match-entries-app &&
                 docker rm match-entries-app &&
                 docker run -d \
                   --name match-entries-app \
                   --restart unless-stopped \
                   -p 5001:5000 \
                   -v match-entries-data:/data \
                   -v match-entries-uploads:/app/static/uploads \
                   ${DOCKER_IMAGE}:${DOCKER_TAG}"
        '''
    }
}
    }

    post {
        success {
            echo 'Match Entries Docker image pushed successfully!'
        }

        failure {
            echo 'Match Entries pipeline failed. Check Jenkins logs.'
        }

        always {
            sh 'docker logout || true'
        }
    }
}
