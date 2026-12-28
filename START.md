My aim is to produce a script that checks arxiv (astro-ph) every day and finds articles that are relevant for me.
Right now I have been using Feedly to do this.
But Feedly has not been properly parsing the RSS feed so I want to roll my own.
Benty Fields is sort of similar to what I want, but I want a more convenient personal thing that has my topical categories.

This should all be a github repository, in this directory, titled "daily_arxiv".

I want you to write code that does a few things:

(1) I have downloaded my Feedly data for categories that I normally categorize manually (in "my boards"). I want to train some sort of classifier based on the title, authors, abstract, and other metadata into these categories in the daily feed.
Here's the categories, you won't need to look on
- chemical evolution https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2F99rFU6SBNfsmoivtmJyijLhx
- dark matter https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FeMuAgnTLCofNhb9IITD0Gx2z
- datasets, methods, instruments https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FwH2zizRRIyt0FdEADHa9tb3V
- first stars https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FGGdLkJOFPLCVvhgfq3L1NSZe
- galaxies https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2F4m42OonsD3x6U3NBacB6qLLg
- globular and star clusters https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FxFWTUvnm6IUpjDj2p6p9D7X8
- high-z https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FukNZ0H5yo2yRVwZPM4Efk9yi
- initial mass function https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FYZ2j6kF7riiqeMViJ2HQH8KV
- MW, LMC, M31 https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FojWsYzMXqwFuzBwgdYFliO0z
- nucleosynthesis https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FE6gFqr5KbmwRhImq2smsoSCa
- r-process and nsm https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FcxrTLxYFYiR5ohpsCVydsV9M
- stars and compact objects https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FGNU63j3V6mk9Qu3yNLkrgTRB
- stellar spectroscopy https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FGTxRuVFQSerZEjvgmZxYO7t9
- streams and halo https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FOU2E3D6E8Re16MFZDgJ3zivc
- supernova and high energy https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FgI0JMNQrSQzZLh4G9vTfNOUZ
- UFDs and dwarf galaxies https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FvTtWuZXYHHTtkvikIpRoFX9w
- white dwarfs https://feedly.com/i/subscription/content/feed%2Fhttps%3A%2F%2Ffeedly.com%2Ff%2FylGLxmJwmYfHUTycCJ7QrKsk

I want to keep track of all articles that are flagged in the different boards. Note that the boards are kind of like tags. So we want to keep some sort of database format (maybe xml to start, but if it gets too big might want to do something more efficient like a small mysql database) that uses arxiv number as the primary key and keeps the metadata with it.
I want the arxiv number, title, author list (comma-separated string), abstract ("summary"), arxiv categories, and my board categories.

You probably will want to look at this:
https://info.arxiv.org/help/api/user-manual.html
I think querying with id_list is best, I did a quick example like this:
https://export.arxiv.org/api/query?id_list=2612.04724,2612.31483
Note that it'll probably capy you to 10 at the start so you'll need to do it sequentially and might get rate limited so it'll take some time to get the whole database.
There will probably be repeated articles saved in this list so you can check.

I don't know what is the best way to do this classification. I hope something better can be done than just running the LLM every time, to save tokens.

(2) Write a script downloads the daily RSS list, and give some instructions in the github README on how to set it to run once a day.
https://info.arxiv.org/help/rss.html 
Should be at this link: https://rss.arxiv.org/rss/astro-ph
Do it on a daily basis. Parse the xml into a useful data format when it downloads.
The articles should be displayed in a website interface (that works on my phone) where I can see recent articles and quickly decide whether to add them to one or more of the existing boards by clicking the category to select/unselect the board.
There should be an automatic classification done already, based on past articles in that board. (We'll retrain the model manually once a year.)
Articles should be sorted so that things in my boards are put first, then everything else. Have a "skip article" category that I can use to deselect articles.
It would be nice to have two different interfaces: one a scrolling webpage, another displaying them one at a time as cards.
Then at the end I want to be able to submit, so that if I add them, they should update my internal database.
Once it's submitted, clear out the "daily log". (If I don't check it for a day, it needs to be updated.)
I want to be able to do this from my phone but it should probably have some sort of password protection, e.g. a .htaccess, not sure what can be done on github websites.

I implicitly was hoping I could host this on my github website in a new jekyll page format (alexji.com, https://github.com/alexji/alexji.github.io).
But if that's not possible then give me some ideas of what is needed to do here.

(2.5) I want to add something that shows whether it cites my papers (and which ones)
It should be possible to use ADS to generate recent arxiv articles that cite papers within a specific ADS library.
I have done some example code in ~/Documents/ads_fun where I have my specific library, an ADS key already set on this computer

(3) I want to also be able to "back date" if for some reason the RSS fails or it doesn't run for some period of time.
I want to be able to send a date range and have it re-download all astro-ph articles, add it to the classifier, and then have me go through the daily update interface for these articles.
https://info.arxiv.org/help/api/index.html
https://info.arxiv.org/help/api/user-manual.html

(4) I want to have a public display of the results in multiple different ways.
- a public website of everything (ideally served from my existing alexji.com website which is a jekyll). I want to be able to give people the option to comment on things like a blog, and also give some sort of rating. I don't know if it should be automatically generated from the database of tagged articles, or if it should be compiled regularly.
- a view of articles from the last
In both cases it should be possible to easily filter on individual board categories
