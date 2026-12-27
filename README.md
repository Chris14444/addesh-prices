# Addesh prices

The prices shown in the Addesh app for Lebanon: food, supermarkets, heating, fuel, rent and bills. This is a test version, not an official source.

`prices.json` names the source and the date of every price. A small program in `bot/` checks the sources five times a day and updates the file by itself.

## How a price gets in

- **Fuel, mazout and gas:** the official list as published by IPT, used only when a second site shows the same number.
- **Fruit, vegetables, meat, eggs:** the Ministry of Agriculture's weekly bulletin. Every number is read in different ways that must agree, and the wholesale and shop prices must fit together.
- **Supermarkets:** collected by SoukCompare from the shops' own sites, then tested every day against Spinneys' own pages. A shop selling another product or size under the same page is left out.
- **Bread:** the shop price of the medium and small white bag, seen every day in at least three supermarkets. The bakery price and the weight come from the ministry's decision, which a person reads.
- **Generators:** the ministry's monthly tariff.
- **Rents by area:** the middle half of what homes advertised now by iSOLD and S-Gestion ask, checked every 3 days. An area with fewer than 5 homes shows no figure. Tripoli, Koura, Saida and the southern suburbs are published figures with their own date.
- **Surprising changes** must be seen again on another day.

If a price cannot be confirmed, the last confirmed one stays with its real date. Firewood, the bakery price of bread and the shops that cannot be read by a program are checked by a person. The owner can change a price with [this form](https://github.com/Chris14444/addesh-prices/issues/new?template=price.yml).

The program follows each site's robots.txt, waits between pages and never goes around a block. If you run one of these sites and want something changed, please open an issue.
