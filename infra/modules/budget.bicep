// Monthly cost budget for the resource group with 80 % and 100 % (actual)
// and 100 % (forecast) notifications, sent to the alert email and the
// action group (PDF 7.7 "Token or cost budget", 7.9 cost controls).

param name string = 'budget-smarthospital'
@description('Monthly budget amount in the billing currency.')
param amount int = 100
@description('First day of the month the budget starts (yyyy-MM-01). Defaults to the current month.')
param startDate string = utcNow('yyyy-MM-01')
param contactEmails array
param actionGroupId string = ''

var groups = empty(actionGroupId) ? [] : [
  actionGroupId
]

resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: name
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    notifications: {
      actual80: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: contactEmails
        contactGroups: groups
      }
      actual100: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Actual'
        contactEmails: contactEmails
        contactGroups: groups
      }
      forecast100: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: contactEmails
        contactGroups: groups
      }
    }
  }
}

output id string = budget.id
