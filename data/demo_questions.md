# Demo Questions & Expected Answers

Use this file for the live demo script, end-to-end testing and semantic-cache threshold calibration.

## 1. Live Demo Script (in order)

| # | Role | Question | Expected result |
|---|---|---|---|
| 1 | Employee | How many days per week can I work remotely? | Up to 3 days; Tue & Thu are anchor days. Source: remote_work_policy.md. **Cache MISS** |
| 2 | Employee | What is the maximum number of remote work days in a week? | Same answer. **Cache HIT** (~50 ms) |
| 3 | Employee | What is the salary band for a Senior Engineer? | No access / "salary bands are confidential, ask your manager or HR" (from handbook). **No salary numbers** |
| 4 | HR | What is the salary band for a Senior Engineer? | L3: EUR 62,000 – 80,000 (Berlin: 71,300 – 92,000). Source: salary_bands PDF. **Cache MISS** (separate role cache) |
| 5 | Employee | How many weeks of parental leave do I get? | Before upload: refers to separate Parental Leave Policy / contact HR |
| 6 | — | *Upload `demo_upload/parental_leave_policy_2026.pdf` (all roles)* | Ingestion runs, the cache is invalidated |
| 7 | Employee | How many weeks of parental leave do I get? | 20 weeks primary, 6 weeks secondary caregiver. **Cache MISS** (invalidated) |
| 8 (optional) | Manager | What was our revenue in Q3 2026? | EUR 14.2M, 5.2% above plan. Employee role → no access |

## 2. Test Questions per Document

| Document | Role(s) | Question | Expected answer |
|---|---|---|---|
| Employee Handbook | All | What are the core working hours? | 10:00–16:00 |
| Employee Handbook | All | How much is the yearly learning budget? | EUR 1,000 |
| Employee Handbook | All | How long is the probation period? | 3 months |
| Leave & Holiday | All | How many annual leave days do I get? | 20 days, +1 per 2 years, max 25 |
| Leave & Holiday | All | Until when can I use carried-over leave days? | Max 5 days, by 31 March |
| Leave & Holiday | All | When do I need a doctor's report? | Sick > 3 consecutive days |
| Remote Work | All | How much is the home office allowance? | EUR 300 one-time + EUR 30/month internet |
| Remote Work | All | How long can I work from abroad? | Up to 20 working days/year, request 4 weeks ahead |
| Expense | All | What is the hotel limit in Berlin? | EUR 200 per night |
| Expense | All | Can I fly business class? | Only flights > 6 h with VP approval |
| Expense | All | What is the meal allowance on international trips? | EUR 60 per day |
| Salary Bands | HR, Manager | What is the bonus target for a Staff Engineer? | 12% (L4) |
| Salary Bands | HR, Manager | What is the merit increase budget for 2026? | 6% of payroll |
| Performance Review | HR, Manager | When is the self-review deadline? | 5 December 2026 |
| Performance Review | HR, Manager | How long is a PIP? | 60 days |
| IT Security | IT, Manager | What is the minimum password length? | 14 characters |
| IT Security | IT, Manager | How fast must critical patches be installed? | Within 72 hours |
| Incident Runbook | IT, Manager | What is the response time for a SEV1? | 15 minutes |
| Incident Runbook | IT, Manager | When must a postmortem be published? | Within 5 business days |
| Q3 Budget | Manager | How much did we spend on cloud in Q3? | EUR 610,000, 8% over budget |
| Q3 Budget | Manager | Is there a hiring freeze? | Non-engineering roles until end of Q1 2027 |

## 3. Semantic Cache Calibration Pairs

Measure the cosine similarity of each pair with `bge-m3`. Choose a threshold that is **above every "different"** pair and **below most "same"** pairs.

### Same meaning → should be a cache HIT
1. How many days per week can I work remotely? | What is the maximum number of remote work days in a week?
2. How many annual leave days do I get? | How much paid vacation do I have per year?
3. What are the core working hours? | During which hours do I have to be available?
4. What is the hotel limit in Berlin? | How much can I spend per night on a hotel in Berlin?
5. What is the minimum password length? | How long does a password have to be?
6. When is my salary paid? | On which day do we receive our salary?
7. How much is the home office allowance? | How much money do I get for home office equipment?
8. What is the response time for a SEV1 incident? | How quickly must we respond to a SEV1?

### Similar wording, different meaning → must be a cache MISS
1. What is the hotel limit in Berlin? | What is the hotel limit in Istanbul?
2. What is the meal allowance on domestic trips? | What is the meal allowance on international trips?
3. How many sick days can I take? | How many annual leave days can I take?
4. What is the bonus target for L3? | What is the bonus target for L4?
5. What is the response time for a SEV1? | What is the response time for a SEV3?
6. How many weeks of leave does the primary caregiver get? | How many weeks of leave does the secondary caregiver get?
7. How long is the probation period? | How long is a performance improvement plan?
