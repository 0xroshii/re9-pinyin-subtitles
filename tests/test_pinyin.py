import pytest

from pinyin_text import expected_tags, stack, tags, wrap


@pytest.mark.parametrize("hanzi, pinyin", [
    ("你好。", "nǐhǎo."),
    ("西安", "xī'ān"),
    ("他是里昂！？", "tā shì Lǐ'áng!?"),
    ("阿什克罗夫特，厄尔庇斯", "āshíkèluófūtè, È'ěrbìsī"),  # the game's font has no capital Ā
    # tone sandhi of 不 and 一
    ("不对，不去，不来。", "bú duì, bú qù, bù lái."),
    ("一个，一样，一起，一天", "yígè, yíyàng, yìqǐ, yìtiān"),
    ("第一，星期一", "dìyī, xīngqīyī"),
    ("第五百一十七页", "dì wǔbǎi yīshíqī yè"),
    ("看一看", "kànyikàn"),
    # erhua
    ("这儿，哪儿，等一会儿", "zhèr, nǎr, děng yíhuìr"),
    ("女儿", "nǚ'ér"),
    # characters with several readings
    ("我得走了。", "wǒ děi zǒu le."),
    ("走得很快", "zǒu de hěnkuài"),
    ("听得到吗？", "tīng de dào ma?"),
    ("小心地走", "xiǎoxīn de zǒu"),
    ("重新，重要，银行，还给我", "chóngxīn, zhòngyào, yínháng, huángěi wǒ"),
    ("绿色", "lǜsè"),
    ("嗯。", "en."),
    # phrases are split into words
    ("我会来的，别过来！", "wǒ huì lái de, bié guòlái!"),
    # punctuation and mixed text
    ("……我不知道……", "...wǒ bù zhīdào..."),
    ("里昂——快跑！", "Lǐ'áng - kuài pǎo!"),
    ("他说：“进来！”", 'tā shuō: "jìnlái!"'),
    ("（枪声）", "(qiāngshēng)"),
    ("BSAA无线电，10:30", "BSAA wúxiàndiàn, 10:30"),
    # line breaks
    ("锁住了。\r\n走吧。", "suǒzhù le.\r\nzǒu ba."),
    ("锁住了。\n走吧。", "suǒzhù le.\nzǒu ba."),
])
def test_convert(converter, hanzi, pinyin):
    assert converter.convert(hanzi) == pinyin


@pytest.mark.parametrize("text", ["", "Hello, world.", "……", "<COLOR FF0000>", "<标签>"])
def test_without_hanzi_is_unchanged(converter, text):
    assert converter.convert(text) == text


@pytest.mark.parametrize("hanzi, pinyin", [
    ('这是<COLOR preset="TextColor3">钥匙</COLOR>。', 'zhè shì <COLOR preset="TextColor3">yàoshi</COLOR>.'),
    ("按<ICON Attack>打开{0}的门", "àn <ICON Attack> dǎkāi {0} de mén"),
    ("<PL 0>来了", "<PL 0> lái le"),
    ("<FONT 4><ITALIC>你好</ITALIC></FONT>", "<FONT 4><ITALIC>nǐhǎo</ITALIC></FONT>"),
    ("<COLOR red>坏</COLOR><COLOR blue>人</COLOR>", "<COLOR red>huài</COLOR> <COLOR blue>rén</COLOR>"),
])
def test_tags(converter, hanzi, pinyin):
    result = converter.convert(hanzi)
    assert result == pinyin
    assert tags(result) == tags(hanzi)


def test_stack_modes():
    zh, py, en = "你好<A>", "nǐhǎo<A>", "Hi <B>"
    assert stack("1", zh, py, en) == "nǐhǎo<A>\r\nHi <B>"
    assert stack("2", zh, py, en) == "你好<A>\r\nnǐhǎo<A>\r\nHi <B>"
    assert stack("3", zh, py, en) == "你好<A>\r\nnǐhǎo<A>"
    assert stack("1", zh, py, " ") == py
    for mode in "123":
        for english in (en, "", zh):
            assert tags(stack(mode, zh, py, english)) == expected_tags(mode, zh, english)


def test_wrap():
    text = "one two three <COLOR a b c>four five</COLOR> six seven"
    result = wrap(text, len, 16)
    assert result.replace("\r\n", " ") == text
    assert tags(result) == tags(text)  # never broken inside a tag, despite its spaces
    assert result.count("\r\n") == 2
    assert wrap("short\nlines", len, 16) == "short\nlines"
    assert wrap("aaaa bbbb\ncc", len, 5) == "aaaa\nbbbb\ncc"
    assert wrap("unbreakable", len, 5) == "unbreakable"
