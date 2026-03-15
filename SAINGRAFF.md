# SAINGRAFF

SainGraff - welsh for Sound Graph is an attempt to create an open, linked (RDF) dataset relating to Welsh music and music in Wales. 

## Context

The world of Welsh music is relatively small and despite easy access to the world of English it is distinct. 
At the same time it appears to be very interconnected, especially the Welsh language music
with its traditional links. 
The connections might offer an interesting subject of study especially when linking
the revival of welsh culture to the revival of welshness. 

## Data

The information is available in many different formats, often already on-line and free to access. 
However, there is no a single holistic, curated, open and linked dataset ready for analysis. 

### Scope

Information in scope of interest are:
 - artists (composers, performers, producersi, instrument makers, album cover artists), 
 - bands
 - songs (or music pieces)
 - locations (place names, towns, cities, venues)
 - melodies (especially for traditional music)
 - song text, lyrics
 - genres 
 - influences

### Sources

Wikipedia and wikibase have a lot of information which is already in linked data format. 
In addition to taking information from there keeping QIds mean future analysis can include the wider data and future additions to wikibase

The National Library of Wales has The Welsh Music Archive - https://www.library.wales/catalogues-searching/about-our-collections/archives/the-welsh-music-archive

Ty Cerdd has Discover Welsh Music website - http://discoverwelshmusic.com/ 

Tracy Cymru (https://trac.cymru) has also useful information, for example https://www.trac.cymru/avanc-national-library which has the avanc collection

Cardiff University has a Welsh Ballands site - https://www.cardiff.ac.uk/special-collections/subject-guides/welsh-ballads which contains some ballands, but also links to scholary articles on the subject, and other useful links

Traditional songs text are at http://www.canu.sesiwn.co.uk/

Another potential sources online
 - https://canugwerin.com/
 - https://www.peoplescollection.wales/
 - Sain Records - some reports of them digitising, and publishing their collection
 - http://www.meucymru.co.uk/


## Technology

The data should be stored as Resource Description Framework in .ttl (Turtle).
The core information should be stored in a custom ontology (a draft version, a starting point is stored in saingraff.ttl). 
Information about data sources, about processing, about lineage should use standard RDF ontologies.

Ontologies to consider
 - https://performedmusicontology.org/
 - https://github.com/motools/musicontology

The project should use python with uv for managing environments and maplib and rdflib for processing the data. 

When processing the data the existing data should not be modified, append only mode to files or any data storage should be used to help understanding how the data develops. 

Any scripts for data processing should have human readable log output, especially those that are long running.

## Process

The data collection and vetting needs to be wrapped up in a multi stage process. 
Initial entry points, facts, should be stored in .ttl file so the process can be restarted multiple times. Data from different sources should be extracted and cleansed and added to the knowledge graph. Some records will be conflicted, or not necessarily right, so they have to be verified, deconflictend, or merged. 

When collecting the data from sources licenses should be considered and any ROBOT.txt files. 

The data processing scripts need to be structured to be able to process individual data sources independently and in a way that doesn't overload the sources - with some sleep time and supporting things like 425 and 429 HTTP response codes. 
