# common-passwords.txt.gz

About 38,000 common and leaked passwords, used to refuse new passwords that attackers try first.

From SecLists, `Passwords/Common-Credentials/xato-net-10-million-passwords-100000.txt`
(https://github.com/danielmiessler/SecLists, MIT license). Kept: entries of 8 or more characters,
lowercased, sorted and de-duplicated. Shorter ones are refused by length anyway.

To rebuild it:

    awk 'length($0)>=8' xato-net-10-million-passwords-100000.txt | tr 'A-Z' 'a-z' | LC_ALL=C sort -u | gzip -9 -n > common-passwords.txt.gz
