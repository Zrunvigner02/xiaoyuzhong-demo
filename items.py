import scrapy


class DocumentItem(scrapy.Item):
    url = scrapy.Field()
    text = scrapy.Field()
    lang_code = scrapy.Field()
