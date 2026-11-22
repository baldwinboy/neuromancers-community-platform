# CI build graph. Only the images that Coolify deploys are built here.

group "default" {
  targets = ["django", "postgres", "go"]
}

target "django" {
  context    = "."
  dockerfile = "compose/production/django/Dockerfile"
  args = {
    GIT_COMMIT_SHA = "unknown"
  }
  tags = ["neuromancers_network_production_django"]
}

target "postgres" {
  context    = "."
  dockerfile = "compose/production/postgres/Dockerfile"
  tags       = ["neuromancers_network_production_postgres"]
}

target "go" {
  context    = "compose/production/go"
  dockerfile = "Dockerfile"
  contexts = {
    src = "./go/tailwind"
  }
  tags = ["neuromancers_network_production_go"]
}
