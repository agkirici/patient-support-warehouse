-- Contacts by the coverage the patient had ON THE DAY of the contact (not today's coverage).
SELECT d.coverage, COUNT(*) AS contacts, ROUND(AVG(f.minutes), 1) AS avg_minutes
FROM fact_contact f JOIN dim_patient d USING (version_id)
GROUP BY d.coverage ORDER BY contacts DESC;

-- Monthly contact volume with a 3-month moving average.
SELECT month, contacts,
       ROUND(AVG(contacts) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_average
FROM (SELECT substr(contact_date, 1, 7) AS month, COUNT(*) AS contacts FROM fact_contact GROUP BY 1)
ORDER BY month;
