// One scheduled/manual Container Apps Job. Parallelism 1 and a replica timeout keep cost bounded.

param name string
param location string = resourceGroup().location
param environmentId string
param image string // pinned by digest
param identityId string
param cronExpression string = '' // empty => manual trigger only
param replicaTimeoutSeconds int = 3600
param env array = []
param command array = [] // overrides the image CMD, e.g. ['python', '-m', 'job', 'all']
param registryServer string = ''
@description('Job secrets: [{ name, keyVaultUrl, identity }]. Values stay in Key Vault.')
param secrets array = []

// In the same resource group: the workload's credential needs its client id, because the identity is user-assigned (ADR-027).
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: last(split(identityId, '/'))
}

resource job 'Microsoft.App/jobs@2024-03-01' = {
  name: name
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    environmentId: environmentId
    configuration: {
      registries: empty(registryServer) ? [] : [{ server: registryServer, identity: identityId }]
      secrets: secrets
      triggerType: empty(cronExpression) ? 'Manual' : 'Schedule'
      replicaTimeout: replicaTimeoutSeconds
      replicaRetryLimit: 1
      manualTriggerConfig: empty(cronExpression) ? { parallelism: 1, replicaCompletionCount: 1 } : null
      scheduleTriggerConfig: empty(cronExpression) ? null : { cronExpression: cronExpression, parallelism: 1, replicaCompletionCount: 1 }
    }
    template: {
      containers: [
        { name: name, image: image, command: empty(command) ? null : command, env: concat([{ name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }], env), resources: { cpu: json('0.5'), memory: '1Gi' } }
      ]
    }
  }
}

output id string = job.id
