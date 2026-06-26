SELECT 'strict_exact_duplicates' AS section, COUNT(*) AS duplicate_groups
FROM (
  SELECT company_name, party_name, invoice_number, invoice_date, outstanding_type, COUNT(*) AS c
  FROM followups
  GROUP BY company_name, party_name, invoice_number, invoice_date, outstanding_type
  HAVING COUNT(*) > 1
) t;

SELECT 'normalized_date_duplicates' AS section, COUNT(*) AS duplicate_groups
FROM (
  SELECT company_name, party_name, invoice_number,
         CASE
           WHEN STR_TO_DATE(invoice_date, '%Y-%m-%d') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%Y-%m-%d'), '%Y-%m-%d')
           WHEN STR_TO_DATE(invoice_date, '%d-%m-%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d-%m-%Y'), '%Y-%m-%d')
           WHEN STR_TO_DATE(invoice_date, '%d/%m/%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d/%m/%Y'), '%Y-%m-%d')
           WHEN STR_TO_DATE(invoice_date, '%Y/%m/%d') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%Y/%m/%d'), '%Y-%m-%d')
           WHEN STR_TO_DATE(invoice_date, '%d.%m.%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d.%m.%Y'), '%Y-%m-%d')
           ELSE invoice_date
         END AS invoice_date_norm,
         outstanding_type,
         COUNT(*) AS c
  FROM followups
  GROUP BY company_name, party_name, invoice_number, invoice_date_norm, outstanding_type
  HAVING COUNT(*) > 1
) t;

SELECT company_name, party_name, invoice_number, invoice_date, outstanding_type, COUNT(*) AS c
FROM followups
GROUP BY company_name, party_name, invoice_number, invoice_date, outstanding_type
HAVING COUNT(*) > 1
ORDER BY c DESC, company_name, party_name
LIMIT 50;

SELECT company_name, party_name, invoice_number,
       CASE
         WHEN STR_TO_DATE(invoice_date, '%Y-%m-%d') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%Y-%m-%d'), '%Y-%m-%d')
         WHEN STR_TO_DATE(invoice_date, '%d-%m-%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d-%m-%Y'), '%Y-%m-%d')
         WHEN STR_TO_DATE(invoice_date, '%d/%m/%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d/%m/%Y'), '%Y-%m-%d')
         WHEN STR_TO_DATE(invoice_date, '%Y/%m/%d') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%Y/%m/%d'), '%Y-%m-%d')
         WHEN STR_TO_DATE(invoice_date, '%d.%m.%Y') IS NOT NULL THEN DATE_FORMAT(STR_TO_DATE(invoice_date, '%d.%m.%Y'), '%Y-%m-%d')
         ELSE invoice_date
       END AS invoice_date_norm,
       outstanding_type,
       COUNT(*) AS c
FROM followups
GROUP BY company_name, party_name, invoice_number, invoice_date_norm, outstanding_type
HAVING COUNT(*) > 1
ORDER BY c DESC, company_name, party_name
LIMIT 50;
