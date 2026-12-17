// Action group for every Smart Hospital alert (PDF Phase 16 step 1):
// e-mail plus an optional webhook (Teams workflow / Slack / PagerDuty).
// USER-SUPPLIED: alertEmails (and optionally webhookUrl). Uses the common
// alert schema so one webhook parser handles metric, log and availability alerts.

param name string = 'ag-smarthospital'
@maxLength(12)
param shortName string = 'shalerts'
@description('USER-SUPPLIED: on-call e-mail addresses.')
param alertEmails array
@description('Optional USER-SUPPLIED webhook URL (e.g. a Teams "When a webhook request is received" workflow). Empty = none.')
@secure()
param webhookUrl string = ''
param tags object = {}

resource ag 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: name
  location: 'global'
  tags: tags
  properties: {
    groupShortName: shortName
    enabled: true
    emailReceivers: [for (e, i) in alertEmails: {
      name: 'oncall-email-${i}'
      emailAddress: e
      useCommonAlertSchema: true
    }]
    webhookReceivers: empty(webhookUrl) ? [] : [
      {
        name: 'oncall-webhook'
        serviceUri: webhookUrl
        useCommonAlertSchema: true
      }
    ]
  }
}

output id string = ag.id
output name string = ag.name
