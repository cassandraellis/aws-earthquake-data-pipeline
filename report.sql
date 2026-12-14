SELECT substr(occurred,1,3)||'0s' AS decade,
 count(*) AS events, max(magnitude) AS peak,
 sum(case when magnitude >= 9 then 1 else 0 end) AS magnitude_9_plus
FROM events GROUP BY 1 ORDER BY 1
