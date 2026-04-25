# AWS Services Integration Map — HMS Microservices v2

## Service → AWS Mapping

| Service          | AWS Service       | Purpose                                              |
|------------------|-------------------|------------------------------------------------------|
| patient_service  | S3                | Store patient documents, discharge summaries         |
| patient_service  | SNS               | Notify next-of-kin on critical status change         |
| patient_service  | SES               | Email discharge summary to patient                   |
| staff_service    | S3                | Store staff profile photos                           |
| staff_service    | CloudWatch        | Log shift coverage metrics                           |
| appointment_service | SQS            | Dead-letter queue for failed booking events          |
| appointment_service | SNS            | SMS/email appointment reminders to patients          |
| payment_service  | S3                | Store payment receipts as PDF                        |
| payment_service  | SES               | Email invoice + receipt to patient                   |
| payment_service  | CloudWatch        | Revenue metrics dashboard                            |
| report_service   | S3                | Store generated CSV/Excel reports                    |
| report_service   | Lambda            | Trigger scheduled report generation                  |
| report_service   | CloudWatch        | Custom metrics for admissions, revenue, workload     |

## Pandas / NumPy Usage Map

| Service          | Library   | Usage                                                |
|------------------|-----------|------------------------------------------------------|
| report_service   | Pandas    | Department analytics, daily trends, pivot tables     |
| report_service   | NumPy     | Statistical ops: mean, std, percentile, correlation  |
| report_service   | Pandas    | Payment revenue aggregation by method/department     |
| report_service   | Pandas    | Staff workload analysis across departments           |
| patient_service  | Pandas    | Batch patient import from CSV (admin utility)        |
| payment_service  | Pandas    | Monthly billing summary export                       |
