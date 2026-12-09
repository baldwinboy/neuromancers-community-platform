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
  attest = ["type=provenance,mode=max", "type=sbom"]
  tags = ["neuromancers_network_production_django"]
}

target "postgres" {
  context    = "."
  dockerfile = "compose/production/postgres/Dockerfile"
  attest = ["type=provenance,mode=max", "type=sbom"]
  tags       = ["neuromancers_network_production_postgres"]
}

target "go" {
  context    = "compose/production/go"
  dockerfile = "Dockerfile"
  contexts = {
    src = "./go/tailwind"
  }
  attest = ["type=provenance,mode=max", "type=sbom"]
  tags = ["neuromancers_network_production_go"]
}
