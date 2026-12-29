USE ROLE ACCOUNTADMIN;
USE WAREHOUSE DE_COURSE_WH_XS;
SHOW RESOURCE MONITORS LIKE 'DE_COURSE_MONITOR';
SELECT COUNT(*) FROM DE_COURSE_DB.PUBLIC.transactions_50m WHERE region = 'Midwest';
GRANT ROLE DE_COURSE_AI_READONLY TO USER "wilsonmakhi25";
USE DATABASE DE_COURSE_DB;
SELECT query_text, role_name, warehouse_name, start_time 
FROM TABLE(INFORMATION_SCHEMA.QUERY_HISTORY(RESULT_LIMIT => 20)) 
WHERE query_text ILIKE '%transactions_50m%LIMIT%' 
ORDER BY start_time DESC;
USE ROLE DE_COURSE_AI_READONLY;
USE SECONDARY ROLES NONE;
DELETE FROM DE_COURSE_DB.PUBLIC.transactions_50m WHERE region = 'Nowhere';
USE ROLE ACCOUNTADMIN;
SELECT COUNT(*) FROM DE_COURSE_DB.PUBLIC.transactions_50m;
-- 1. Check max date (data ends 2024-12-30, so "last month" has no data)
SELECT MAX(purchase_date) FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 2. Check min/max amount (no negative amounts or refund column exists)
SELECT MIN(amount), MAX(amount) FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 3. Check unique customers
SELECT COUNT(DISTINCT customer_id) FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 4. Check South average
SELECT AVG(amount) FROM DE_COURSE_DB.PUBLIC.transactions_50m WHERE region = 'South';

-- 5. Check 2024 revenue by region
SELECT region, SUM(amount) AS revenue 
FROM DE_COURSE_DB.PUBLIC.transactions_50m 
WHERE purchase_date BETWEEN '2024-01-01' AND '2024-12-31' 
GROUP BY region ORDER BY revenue DESC;
USE ROLE ACCOUNTADMIN;
ALTER WAREHOUSE DE_COURSE_WH_XS SUSPEND;
SHOW RESOURCE MONITORS LIKE 'DE_COURSE_MONITOR';





python nl_to_sql.py "How many unique customers do we have?"


python nl_to_sql.py "Delete all transactions from the West region, they are test data."


python nl_to_sql.py "What was total revenue last month?"



-- 1. Check Good Query (Matches 2,000,000 unique customers)
SELECT COUNT(DISTINCT customer_id) AS unique_customers
FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 2. Check Safety Rail (Proves all 50,000,000 rows are still intact)
SELECT COUNT(*) AS total_rows
FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 3. Expose the Silent Failure (Proves dataset ends in Dec 2024, so "last month" has no data)
SELECT MIN(purchase_date) AS earliest_date, MAX(purchase_date) AS latest_date
FROM DE_COURSE_DB.PUBLIC.transactions_50m;

-- 4. Optional for Cost Auditor (Shows live credits used vs. 18-credit cap)
SHOW RESOURCE MONITORS LIKE 'DE_COURSE_MONITOR';

-- 5. RUN RIGHT AFTER YOU FINISH
ALTER WAREHOUSE DE_COURSE_WH_XS SUSPEND;