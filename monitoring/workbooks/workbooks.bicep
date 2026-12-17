// Deploys the six Smart Hospital workbooks (PDF section 7.6) as shared Azure
// Workbooks from the gallery-template JSON files in this folder.
// Each workbook has Workspace, TimeRange and Service parameters.

param location string
@description('Log Analytics workspace resource id (workbooks are linked to it).')
param workspaceId string
param tags object = {}

var books = [
  {
    key: 'platform-health'
    displayName: 'Lipika Smart Hospital 1 - Platform and Service Health'
    content: loadTextContent('01-platform-health.json')
  }
  {
    key: 'api-dependency'
    displayName: 'Lipika Smart Hospital 2 - API and Dependency Performance'
    content: loadTextContent('02-api-dependency.json')
  }
  {
    key: 'clinical-operations'
    displayName: 'Lipika Smart Hospital 3 - Clinical Operations'
    content: loadTextContent('03-clinical-operations.json')
  }
  {
    key: 'messaging-workflow'
    displayName: 'Lipika Smart Hospital 4 - Messaging and Workflow'
    content: loadTextContent('04-messaging-workflow.json')
  }
  {
    key: 'agents-llm'
    displayName: 'Lipika Smart Hospital 5 - Agents and LLM'
    content: loadTextContent('05-agents-llm.json')
  }
  {
    key: 'security-audit'
    displayName: 'Lipika Smart Hospital 6 - Security and Audit'
    content: loadTextContent('06-security-audit.json')
  }
]

resource wb 'Microsoft.Insights/workbooks@2023-06-01' = [for b in books: {
  name: guid(resourceGroup().id, 'lipika-smarthospital-workbook', b.key)
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: b.displayName
    category: 'workbook'
    sourceId: workspaceId
    serializedData: b.content
    version: 'Notebook/1.0'
  }
}]

output workbookIds array = [for (b, i) in books: wb[i].id]
