# -*- coding: utf-8 -*-
"""行业分类规则库：关键词 + HS 编码前缀 + 公司名特征"""
import re

# 每个行业: name=标准行业名, kw=产品/描述关键词, hs=HS编码前4位, nkw=公司名/域名关键词
INDUSTRIES = [
    dict(name='宠物用品', kw=[
        'pet', 'pets', 'pet supply', 'pet supplies', 'pet product', 'pet products', 'pet shop',
        'pet store', 'pet food', 'dog', 'dogs', 'doggy', 'puppy', 'puppies', 'cat', 'cats',
        'kitten', 'kittens', 'canine', 'feline', 'dog food', 'cat food', 'pet treat', 'dog treat',
        'cat treat', 'cat litter', 'litter box', 'litter liner', 'dog leash', 'pet leash',
        'dog collar', 'pet collar', 'dog harness', 'pet harness', 'pet bed', 'dog bed', 'pet toy',
        'dog toy', 'cat toy', 'chew toy', 'pet grooming', 'pet shampoo', 'dog shampoo',
        'aquarium', 'fish tank', 'fish food', 'bird cage', 'reptile', 'terrarium', 'veterinary',
        'veterinarian', 'animal clinic', 'pet carrier', 'dog crate', 'poop bag', 'dog poop bag',
        'cat tree', 'scratching post', '宠物', '猫砂', '狗粮', '猫粮', '宠物用品', '宠物食品',
    ], hs=['2309', '4201', '6306'], nkw=[
        'pet', 'pets', 'petco', 'petsmart', 'petland', 'pet supply', 'pet shop', 'pet store',
        'dog', 'cat', 'kennel', 'animal', 'vet', 'veterinary', 'aquarium', 'aqua', '宠物',
    ]),
    dict(name='宠物食品', kw=[
        'pet food', 'dog food', 'cat food', 'pet treat', 'dog treat', 'cat treat', 'pet chew',
        'animal feed', 'pet snack', '狗粮', '猫粮', '宠物食品', '宠物零食',
    ], hs=['2309'], nkw=['pet food', 'dog food', 'cat food']),

    dict(name='塑料包装制品', kw=[
        'trash bag', 'trash bags', 'garbage bag', 'garbage bags', 'refuse sack', 'bin liner',
        'bin bag', 'rubbish bag', 'waste bag', 'waste sacks', 'polybag', 'poly bag',
        'plastic bag', 'plastic bags', 'ziplock', 'zipper bag', 'opp bag', 'cellophane bag',
        't shirt bag', 'carrier bag', 'shopping bag', 'packaging bag', 'compostable bag',
        'biodegradable bag', 'biodegradable plastic bag', 'compostable plastic bag',
        'dog poop bag', 'poop bag', 'trash can liner', 'can liner', 'garbage sack',
        'plastic sack', 'heavy duty bag', '垃圾袋', '塑料袋', '包装袋', '连卷袋', '购物袋',
    ], hs=['3923', '6305'], nkw=['bag', 'pack', 'poly', 'plastic bag', 'trash']),

    dict(name='纸类包装与纸制品', kw=[
        'paper bag', 'paper bags', 'kraft bag', 'paper box', 'paper boxes', 'carton', 'cartons',
        'corrugated', 'paper cup', 'paper bowl', 'paper lunch box', 'paper container',
        'paper packaging', 'napkin', 'napkins', 'serviette', 'tissue paper', 'toilet paper',
        'paper towel', 'perfume box', 'packing box', 'gift box', 'paper plate', '纸袋', '纸箱',
        '纸杯', '纸碗', '餐盒', '抽纸', '纸巾',
    ], hs=['4819', '4818', '4823', '4821'], nkw=['paper', 'carton', 'pack', 'box']),

    dict(name='家居与日用百货', kw=[
        'houseware', 'housewares', 'household', 'homeware', 'home ware', 'kitchenware',
        'kitchen ware', 'storage box', 'storage bin', 'organizer', 'laundry basket', 'hanger',
        'dish rack', 'dustbin', 'trash can', 'broom', 'mop', 'bath mat', 'table mat', 'placemat',
        'apron', 'home decoration', 'home decor', 'domestic decoration', 'candle holder',
        'vase', 'curtain', 'shower curtain', 'table cover', 'table cloth', '家居', '日用',
        '收纳', '收纳盒', '置物架',
    ], hs=['3924', '6302', '7323', '3926'], nkw=['home', 'house', 'living', 'decor', 'houseware']),

    dict(name='家用电器', kw=[
        'home appliance', 'household appliance', 'home appliances', 'blender', 'hand blender',
        'juicer', 'mixer', 'hand mixer', 'egg beater', 'eggbeater', 'breadmaker', 'bread maker',
        'air fryer', 'airfryer', 'coffee grinder', 'coffee machine', 'coffee maker',
        'electric kettle', 'chopper', 'food processor', 'popcorn machine', 'electric lunch box',
        'heating lunch box', 'rice cooker', 'toaster', 'vacuum cleaner', 'water dispenser',
        'humidifier', 'electric heater', 'ice maker', 'yogurt maker', 'meat grinder',
        'food washer', 'disinfector', 'dishwasher', 'electric cooking pot', 'cookware',
        'fascia gun', 'eye mask massager', 'massager', 'fan heater', 'electric fan',
        'electric breadmaker', 'kitchen automatic', '电动', '搅拌机', '榨汁机', '面包机',
        '空气炸锅', '料理机', '电饭煲', '咖啡机', '电热水壶', '小家电', '家用电器', '破壁机',
    ], hs=['8509', '8516', '8508'], nkw=['appliance', 'electric', 'kitchen', 'home']),

    dict(name='照明灯具', kw=[
        'lamp', 'lamps', 'led light', 'led lights', 'led lighting', 'led lamp', 'lighting',
        'light bulb', 'bulb', 'bulbs', 'chandelier', 'flashlight', 'torch light', 'headlamp',
        'headlight', 'stage light', 'stage lighting', 'downlight', 'spotlight', 'tube light',
        'panel light', 'street light', 'work light', 'camping light', 'night light', 'heat lamp',
        'infrared bulb', 'led backlight', '灯具', '灯泡', '照明', '台灯', '射灯', '灯饰',
    ], hs=['9405', '8539'], nkw=['light', 'lamp', 'led', 'lighting', '照明']),

    dict(name='风机与真空设备', kw=[
        'blower', 'blowers', 'side channel blower', 'ring blower', 'regenerative blower',
        'roots blower', 'centrifugal blower', 'radial blower', 'vortex blower', 'turbo blower',
        'turbine blower', 'high pressure blower', 'medium pressure blower', 'industrial blower',
        'vacuum pump', 'vacuum pumps', 'air pump', 'air pumps', 'air blower', 'air compressor',
        'compressor', 'ventilation', 'duct fan', 'inline fan', 'box fan', 'tube fan', 'roof fan',
        'axial fan', 'centrifugal fan', 'air knife', 'air drying', 'dust collection',
        'dust collector', 'pneumatic conveyor', 'pneumatic conveying', 'vacuum conveyor',
        'vacuum feeder', 'vacuum loader', 'vacuum lifter', 'vacuum lifting', 'soplador',
        'ventilador', 'bomba de aire', '风机', '鼓风机', '真空泵', '气泵', '空压机', '通风',
        '除尘', '真空搬运', '气力输送',
    ], hs=['8414', '8421', '8417'], nkw=['blower', 'vacuum', 'fan', 'air', 'pump', 'ventil']),

    dict(name='泵阀管件与流体设备', kw=[
        'pump', 'pumps', 'water pump', 'submersible pump', 'sewage pump', 'solar pump',
        'fuel pump', 'valve', 'valves', 'ball valve', 'butterfly valve', 'gate valve',
        'check valve', 'solenoid valve', 'hose valve', 'flange', 'flanges', 'pipe fitting',
        'pipe fittings', 'hose', 'coupling', 'water meter', 'flow meter', '水泵', '阀门',
        '法兰', '管件', '流量计',
    ], hs=['8413', '8481', '7307', '9028'], nkw=['pump', 'valve', 'fluid', 'pipe']),

    dict(name='机械加工与机床', kw=[
        'cnc', 'cnc machining', 'cnc machined', 'machining', 'machining center', 'milling',
        'milling machine', 'lathe', 'boring', 'boring mill', 'grinder', 'grinding machine',
        'surface grinder', 'flat grinder', 'drilling machine', 'edm', 'spark machine',
        'mirror edm', 'wire edm', 'laser cutting', 'laser cutter', 'laser engraving',
        'laser marking', 'laser welding', 'laser cleaning', 'shearing machine', 'bending',
        'press brake', 'plasma cutting', 'metal processing', 'metal process', 'precision metal',
        'metalworking', 'metal working', 'machine work', 'mechanical processing',
        'mechanical working', 'parts processing', 'hardware machining', 'hardware processing',
        'machined parts', 'turning', 'tooling', 'die', 'mold making', 'mould making',
        '机床', '加工中心', '铣床', '磨床', '车床', '激光切割', '钣金', '机加工', '数控',
        '模具',
    ], hs=['8456', '8457', '8458', '8459', '8460', '8461', '8462', '8463', '8207', '8480'],
       nkw=['cnc', 'machin', 'precision', 'tool', 'metal', 'mold']),

    dict(name='包装机械', kw=[
        'bag machine', 'bag making machine', 'filling machine', 'filling system', 'sealing machine',
        'sealing machine', 'strapping machine', 'strapping', 'strapper', 'tensioner',
        'labeling machine', 'label machine', 'packing machine', 'packaging machine',
        'wrapping machine', 'flow wrapping', 'flowpack', 'flow pack', 'bottle blowing machine',
        'blow molding', 'cup forming', 'bowl forming', 'lunch box machine', 'hand folding machine',
        'sheet machine', 'egg package', 'vertical packing machine', 'printing machine',
        '包装机', '灌装机', '封口机', '打包机', '贴标机', '吹瓶机', '成型机',
    ], hs=['8422', '8477', '8441'], nkw=['pack', 'machine', 'packaging']),

    dict(name='橡塑原料与树脂', kw=[
        'plastic granule', 'plastic granules', 'plastic resin', 'synthetic resin', 'resin',
        'pvc resin', 'abs', 'abs granules', 'eva', 'ethylene vinyl acetate', 'polyethylene',
        'polypropylene', 'polycarbonate', 'poe', 'copolymer', 'hexene', 'polymer', 'polymers',
        'masterbatch', 'plastic material', 'plastic raw material', 'nylon', 'hdpe', 'ldpe',
        'polymer of ethylene', 'polymers of ethylene', 'chlorinated polyethylene',
        'ethylene acrylic acid', 'synthetic resin for plastic', 'plastic granule',
        '塑料颗粒', '塑胶原料', '树脂', '聚乙烯', '聚丙烯', '色母',
    ], hs=['3901', '3902', '3903', '3904', '3906', '3907', '3908', '3911', '3912', '3913',
           '3915', '3920', '3921'], nkw=['plastic', 'polymer', 'resin', 'chemical']),

    dict(name='化工与精细化工', kw=[
        'chemical', 'chemicals', 'chemical processing', 'flocculation', 'flocculant',
        'poly aluminum chloride', 'pac', 'polyacrylamide', 'pam', 'water treatment chemical',
        'pharmaceutical intermediate', 'intermediate', 'intermediates', 'pigment',
        'titanium dioxide', 'additive', 'solvent', 'surfactant', 'adhesive', 'glue',
        'water soluble fertilizer', 'fertilizer', 'quartz powder', '化工', '絮凝剂',
        '聚合氯化铝', '聚丙烯酰胺', '中间体', '助剂', '肥料', '胶水',
    ], hs=['2827', '2833', '2836', '3206', '3208', '3209', '3402', '3506', '3808', '3812',
           '3814', '3824', '3105'], nkw=['chemical', 'chem', 'polymer', 'industry']),

    dict(name='塑料制品与注塑', kw=[
        'plastic product', 'plastic products', 'injection molding', 'injection moulding',
        'plastic mold', 'plastic mould', 'plastic part', 'plastic parts', 'plastic cap',
        'plastic jar', 'plastic bottle', 'plastic can', 'plastic box', 'plastic container',
        'plastic cup', 'plastic tray', 'plastic film', 'pvc film', 'plastic sheet',
        'plastic milk powder can', 'plastic hanger', 'plastic injection', 'dispensing bottle',
        '塑料制品', '注塑', '塑料模具', '塑料件', '塑料瓶', '塑料罐',
    ], hs=['3926', '3925', '3922'], nkw=['plastic', 'mold', 'pack']),

    dict(name='硅胶与橡胶制品', kw=[
        'silicone', 'silicones', 'silicone rubber', 'silicone product', 'silicone products',
        'silicone mat', 'silicone bib', 'silicone toy', 'silicone placemat', 'silicone gel',
        'silica gel', 'silicone bottle', 'silicone fiberglass', 'silica gel daily',
        'rubber', 'rubber product', 'rubber products', 'extruded rubber', 'extruded epdm',
        'epdm', 'gasket', 'gaskets', 'seal gasket', 'extruded gasket', 'extruded seal',
        'silicone tube', 'silicone hose', 'o ring', '硅胶', '橡胶', '密封圈', '胶垫', '密封件',
    ], hs=['4008', '4009', '4016', '4017', '3926'], nkw=['silicone', 'rubber', 'seal', 'gasket']),

    dict(name='美容化妆与个护', kw=[
        'mascara', 'eyeliner', 'eyeliner pen', 'liquid eyeliner', 'adhesive eyeliner',
        'eyeshadow', 'lipstick', 'lip gloss', 'lipgloss', 'makeup', 'make up', 'cosmetic',
        'cosmetics', 'perfume', 'fragrance', 'skincare', 'skin care', 'face cream', 'serum',
        'facial', 'beauty', 'esthetic', 'esthetician', 'aesthetician', 'nail polish', 'nailcare',
        'nail care', 'manicure', 'pedicure', 'depilatory', 'hair removal', 'hard wax', 'waxing',
        'wax warmer', 'wax heater', 'wax beans', 'wax beads', 'paraffin', 'spa', 'lash',
        'lashes', 'eyelash', 'brow', 'eyebrow', 'eyebrow gel', 'styling', 'stylist', 'wig',
        'toupee', 'hair extension', 'hair mask', 'hair shampoo', 'hair treatment', 'makeup brush',
        'cosmetic brush', 'kabuki brush', '化妆品', '彩妆', '眼线', '口红', '睫毛', '美甲',
        '香水', '护肤', '脱毛', '假发', '美容', '洗护',
    ], hs=['3304', '3305', '3306', '3307', '6704', '9616', '8214'], nkw=['beauty', 'cosmetic',
        'makeup', 'spa', 'nail', 'hair', 'lash', 'skin', 'perfume']),

    dict(name='个护卫生用品', kw=[
        'diaper', 'diapers', 'nappy', 'nappies', 'baby diaper', 'adult diaper', 'pull up',
        'pull ups', 'sanitary pad', 'sanitary pads', 'sanitary napkin', 'sanitary towel',
        'panty liner', 'wet wipes', 'wet wipe', 'baby wipes', 'adult wipes', '纸尿裤', '拉拉裤',
        '卫生巾', '湿巾', '护理垫', '尿裤',
    ], hs=['9619', '4818', '3401'], nkw=['diaper', 'baby', 'hygiene', 'wipe']),

    dict(name='服装与面料', kw=[
        'apparel', 'clothing', 'clothes', 'garment', 'garments', 't shirt', 'tshirt', 'polo shirt',
        'shirt', 'shirts', 'shorts', 'pants', 'trousers', 'lingerie', 'underwear', 'bra',
        'swimwear', 'wedding dress', 'dress', 'dresses', 'jeans', 'jacket', 'coat', 'uniform',
        'uniforms', 'nursing scrubs', 'scrubs', 'sportswear', 'sport pant', 'custom sports clothes',
        'fabric', 'fabrics', 'textile', 'textiles', 'knitted fabric', 'lace', 'lace fabric',
        'chemical lace', 'embroidery lace', 'leavers lace', 'rigid lace', 'guppure', 'guipure',
        'mesh fabric', 'spandex', 'lycra', 'cotton fabric', 'polyester fabric', 'print textile',
        'print on demand', 'all over lace', 'textronic lace', 'apparel accessories', '服装',
        '面料', '蕾丝', '内衣', '针织', '印花', '袜子', '布料', '纺织',
    ], hs=['6101', '6102', '6103', '6104', '6105', '6106', '6107', '6108', '6109', '6110',
           '6111', '6112', '6113', '6114', '6115', '6116', '6117', '6201', '6202', '6203',
           '6204', '6205', '6206', '6207', '6208', '6209', '6210', '6211', '6212', '6213',
           '6214', '6215', '6216', '6217', '6001', '6002', '6003', '6004', '6005', '6006',
           '5801', '5802', '5803', '5804', '5806', '5807', '5808', '5809', '5810',
           '5208', '5209', '5210', '5211', '5212', '5407', '5512', '5513', '5514', '5515',
           '5516'], nkw=['textile', 'apparel', 'garment', 'fashion', 'lace', 'fabric', 'clothes']),

    dict(name='家纺布艺', kw=[
        'bedding', 'bed linen', 'bed sheet', 'bedsheet', 'hotel bedding', 'duvet', 'duvet cover',
        'quilt', 'quilt cover', 'pillow', 'pillowcase', 'pillow case', 'cushion', 'cushion cover',
        'mattress protector', 'towel', 'towels', 'hotel towel', 'bath robe', 'bathrobe',
        'blanket', 'blankets', 'tablecloth', 'table cloth', 'rug', 'rugs', 'carpet', 'carpets',
        'floor mat', 'bedspread', '家纺', '床品', '被子', '枕头', '毛巾', '毛毯', '浴袍',
        '地毯', '抱枕',
    ], hs=['6302', '6303', '6304', '5701', '5702', '5703', '5704', '5705', '9404'],
       nkw=['textile', 'home', 'bedding', 'linen']),

    dict(name='鞋类与鞋材', kw=[
        'footwear', 'shoe', 'shoes', 'sneaker', 'sneakers', 'boot', 'boots', 'slipper',
        'slippers', 'sandal', 'sandals', 'shoe lace', 'shoelace', 'shoelaces', 'lace shoes',
        'shoe sole', 'insole', 'outsole', '鞋', '鞋带', '拖鞋', '运动鞋', '鞋材',
    ], hs=['6401', '6402', '6403', '6404', '6405', '6406'], nkw=['shoe', 'footwear', 'boot']),

    dict(name='箱包与手袋', kw=[
        'handbag', 'hand bag', 'handbags', 'backpack', 'backpacks', 'luggage', 'suitcase',
        'trolley bag', 'cooler bag', 'tote bag', 'cosmetic bag', 'wallet', 'purse', 'briefcase',
        'travel bag', 'shoulder bag', '箱包', '手袋', '背包', '行李箱', '保温包', '手提包',
    ], hs=['4202', '4203'], nkw=['bag', 'luggage', 'handbag', 'case']),

    dict(name='玩具与婴童用品', kw=[
        'toy', 'toys', 'teether', 'teethers', 'baby product', 'baby products', 'baby toy',
        'silicone toy', 'popit', 'fidget', 'doll', 'dolls', 'plush', 'building block',
        'puzzle', 'rc toy', 'baby bib', 'silicone bibs', 'baby bottle', 'pacifier', 'stroller',
        'autism silicone toy', 'baby silicone', 'infant', 'toddler', '玩具', '牙胶', '婴儿',
        '奶瓶', '益智', '童装', '婴童',
    ], hs=['9503', '9505', '3924', '4014'], nkw=['toy', 'baby', 'kids', 'infant', 'child']),

    dict(name='游戏与电子娱乐', kw=[
        'gamepad', 'game pad', 'joystick', 'game console', 'game consoles', 'game handle',
        'controller', 'controllers', 'video game', 'gaming', 'playstation', 'xbox', 'nintendo',
        'game controller', 'phone game controller', '游戏手柄', '游戏机', '手柄',
    ], hs=['9504', '9503'], nkw=['game', 'gaming', 'console']),

    dict(name='消费电子与影音', kw=[
        'headphone', 'headphones', 'headset', 'headsets', 'earphone', 'earphones',
        'bluetooth headset', 'speaker', 'speakers', 'speaker box', 'microphone', 'microphones',
        'audio mixer', 'smart watch', 'smartwatch', 'power bank', 'charger', 'chargers',
        'power adapter', 'power supply', 'power station', 'power splitter', 'antenna', 'antennas',
        'transistor', 'memory card', 'sd card', 'tf card', 'pcie card', 'disk drive', 'cpu',
        'server', 'computer mouse', 'mouse pad', 'keyboard', 'monitor', 'field monitor',
        'cctv camera', 'ip camera', 'wifi camera', 'spy camera', 'trail camera', 'hunting camera',
        'solar battery camera', 'webcam', 'ai voice mouse', 'voice mouse', '耳机', '音箱',
        '麦克风', '智能手表', '充电器', '电源', '移动电源', '天线', '摄像头', '鼠标',
        '显示器', '蓝牙',
    ], hs=['8518', '8517', '8504', '8507', '8523', '8525', '8528', '8471', '8473', '8541',
           '8542', '8536', '8537', '8544'], nkw=['electronic', 'audio', 'tech', 'sound',
        'digital', 'camera', 'computer']),

    dict(name='电脑与办公设备', kw=[
        'computer', 'computers', 'laptop', 'notebook computer', 'desktop', 'printer', 'printers',
        'laser printer', 'uv printer', 'dtg printer', 'flatbed printer', 'digital printer',
        'inkjet', 'toner', 'toner cartridge', 'scanner', 'projector', 'photocopier', 'pc',
        '电脑', '笔记本', '打印机', '扫描仪', '投影', '一体机',
    ], hs=['8443', '8471', '8473'], nkw=['computer', 'print', 'tech', 'office']),

    dict(name='办公文具与纸品印刷', kw=[
        'stationery', 'stationery set', 'stationery sets', 'pen', 'pens', 'marker', 'markers',
        'pencil', 'notebook', 'note book', 'notebooks', 'book', 'books', 'art book', 'board book',
        'children book', 'comic book', 'comics', 'novel', 'paperback', 'greeting card',
        'greeting cards', 'card', 'cards', 'sticker', 'stickers', 'sealing sticker', 'label',
        'labels', 'gift wrapping', 'wrapping paper', 'calendar', 'diary', 'libros',
        '文具', '笔记本', '书籍', '贺卡', '贴纸', '标签', '日历',
    ], hs=['4820', '4821', '4901', '4902', '4903', '4909', '4910', '4911', '9608', '9609'],
       nkw=['stationery', 'paper', 'print', 'book', 'office']),

    dict(name='家具', kw=[
        'furniture', 'furnitures', 'chair', 'chairs', 'sofa', 'sofas', 'table', 'tables',
        'desk', 'desks', 'bed frame', 'mattress', 'mattresses', 'cabinet', 'cabinets',
        'wardrobe', 'armoire', 'shelf', 'shelving', 'stool', 'bench', 'office furniture',
        'home furniture', 'dining table', 'coffee table', 'furniture part', '家具', '沙发',
        '椅子', '桌', '衣柜', '床架', '床垫',
    ], hs=['9401', '9403', '9404'], nkw=['furniture', 'chair', 'sofa', 'home', 'mueble']),

    dict(name='建材与石材陶瓷', kw=[
        'building material', 'building materials', 'tile', 'tiles', 'marble', 'granite', 'stone',
        'natural stone', 'quartz', 'quartz slab', 'quartz stone', 'engineered wood flooring',
        'wood flooring', 'parquet', 'pu panel', 'wall panel', 'ceiling', 'gypsum', 'cement',
        'stainless steel niche', 'sanitary ware', 'bathroom vanity', 'ceramic', 'porcelain',
        'countertop', 'mosaic', '建材', '石材', '大理石', '瓷砖', '石英石', '地板', '卫浴',
        '花岗岩', '陶瓷',
    ], hs=['2515', '2516', '2517', '6802', '6809', '6810', '6907', '6908', '6910', '4411',
           '4412', '4418', '7308', '7604'], nkw=['stone', 'marble', 'tile', 'building',
        'construction', 'ceramic']),

    dict(name='五金工具与紧固件', kw=[
        'hardware tool', 'hardware tools', 'hardware', 'tool', 'tools', 'hand tool', 'power tool',
        'axe', 'axes', 'wrench', 'screwdriver', 'drill bit', 'saw blade', 'cutting edge', 'knife',
        'blade', 'fastener', 'fasteners', 'screw', 'screws', 'bolt', 'bolts', 'nut', 'nuts',
        'rivet', 'rivets', 'ball screw', 'bearing', 'bearings', 'spring', 'springs', 'chain',
        'metal chain', 'snap ring', 'hinged snap ring', 'book ring', 'wire', 'steel wire',
        'titanium wire', 'alloy steel', 'steel', 'aluminum', 'aluminium', 'casting roller',
        'continuous casting roller', '五金', '工具', '螺丝', '轴承', '弹簧', '链条', '钢丝',
        '钢材', '铝材', '紧固件',
    ], hs=['7318', '7326', '8201', '8202', '8203', '8204', '8205', '8206', '8207', '8482',
           '8483', '7312', '7217', '7229', '7601', '7604', '7605', '7616'],
       nkw=['hardware', 'tool', 'steel', 'metal', 'fastener', 'bearing']),

    dict(name='汽车及配件', kw=[
        'auto part', 'auto parts', 'automobile', 'automotive', 'car accessory', 'car accessories',
        'car tire', 'tire', 'tires', 'truck tyre', 'tyre', 'brake', 'auto brake', 'steering',
        'transmission', 'engine', 'engine parts', 'engine spare parts', 'spark plug', 'air filter',
        'oil filter', 'shock absorber', 'bumper', 'car refrigerator', 'car seat', 'car cover',
        'vehicle part', 'diesel generator spare parts', 'gasoline generator', 'generator',
        '汽车配件', '汽配', '轮胎', '刹车', '发动机', '变速箱', '汽车',
    ], hs=['8703', '8708', '4011', '4012', '8511', '8512', '8407', '8408', '8502'],
       nkw=['auto', 'car', 'motor', 'tire', 'automotive', 'vehicle']),

    dict(name='自行车电动车与摩托配件', kw=[
        'bicycle', 'bicycles', 'bike', 'bikes', 'mtb', 'bike frame', 'bike wheel', 'wheelset',
        'carbon bike', 'bicycle light', 'bike light', 'e bike', 'ebike', 'electric bicycle',
        'electric bike', 'bicycle helmet', 'bike helmet', 'bike kit', 'bike brake', 'bike motor',
        'bike battery', 'bike switch', 'bike tire', 'bike spare parts', 'scooter', 'scooters',
        'stunt scooter', 'pro scooter', 'electric scooter', 'scooter part', 'scooter parts',
        'scooter accessory', 'scooter battery', 'scooter controller', 'scooter motor',
        'scooter tire', 'motorcycle', 'motorcycle lift', 'cycling', 'jogger', '自行车', '电动车',
        '滑板车', '摩托车', '骑行', '单车', '电动自行车',
    ], hs=['8711', '8712', '8714', '871160'], nkw=['bike', 'bicycle', 'scooter', 'cycle', 'motor']),

    dict(name='电动交通工具', kw=[
        'electric vehicle', 'electric car', 'electric vehicles', 'high speed vehicle',
        'ev charger', 'charging station', 'dc charger', '电动汽车', '新能源车',
    ], hs=['8703', '8702'], nkw=['ev', 'electric vehicle']),

    dict(name='医疗器械与健康护理', kw=[
        'medical device', 'medical devices', 'medical component', 'medical components',
        'cpap', 'cpap mask', 'cpap filter', 'nasal mask', 'headgear', 'headgear band',
        'specimen collection swab', 'swab', 'swabs', 'test kit', 'rapid test', 'thermometer',
        'blood pressure', 'oxygen concentrator', 'nebulizer', 'wheelchair', 'hospital bed',
        'surgical', 'syringe', 'needle', 'precision medical', 'fetal heart rate monitor',
        'medicine', 'pharmaceuticals', '医疗器械', '口罩', '防护服', '检测试剂', '制氧机',
        '呼吸机', '医疗',
    ], hs=['9018', '9019', '9020', '9021', '9027', '3005', '3006', '3822'],
       nkw=['medical', 'med', 'health', 'hospital', 'clinic', 'care']),

    dict(name='农林业与养殖设备', kw=[
        'agriculture', 'agricultural', 'agriculture machine', 'farming', 'farm', 'fish farming',
        'aquaculture', 'vertical farm', 'greenhouse', 'irrigation', 'sprayer', 'seed', 'seeds',
        'grain', 'harvester', 'poultry', 'livestock', 'agriculture spare parts', '农业', '农机',
        '养殖', '水产', '温室', '灌溉', '种子', '畜牧',
    ], hs=['8432', '8433', '8436', '8424', '1209', '1005'], nkw=['agri', 'farm', 'seed', 'garden']),

    dict(name='食品与饮料', kw=[
        'food', 'foods', 'snack', 'snacks', 'tea', 'coffee', 'pepper', 'spice', 'spices',
        'crispy rice', 'potato chip', 'biscuit', 'bakery', 'beverage', 'juice', 'wine', 'wines',
        'seafood', 'sea food', 'canned', 'frozen food', 'candy', 'chocolate', 'noodles', 'rice',
        'flower tea', '食品', '零食', '茶叶', '咖啡', '调味', '饮料', '红酒', '海鲜', '饼干',
    ], hs=['1601', '1602', '1603', '1604', '1605', '1704', '1806', '1901', '1902', '1904',
           '1905', '2001', '2002', '2003', '2004', '2005', '2006', '2007', '2008', '2009',
           '2101', '2103', '2104', '2105', '2106', '0901', '0902', '0904', '1006', '2202',
           '2204'], nkw=['food', 'tea', 'coffee', 'snack', 'wine', 'beverage']),

    dict(name='水处理与环保设备', kw=[
        'water treatment', 'wastewater', 'waste water', 'sewage', 'sewage aeration', 'aeration',
        'water filtration', 'filtration', 'filtration system', 'reverse osmosis', 'ro system',
        'water purifier', 'water filter', 'environment', 'environmental', 'waste management',
        'recycling', 'water chemistry', 'waste water and plating', '水处理', '污水', '环保',
        '过滤', '净水', '曝气',
    ], hs=['8421', '8413', '3824'], nkw=['water', 'env', 'waste', 'filter', 'aqua']),

    dict(name='消防与安防', kw=[
        'fire extinguisher', 'fire extinguishers', 'fire fighting', 'fire fighting equipment',
        'fire alarm', 'smoke detector', 'security camera', 'alarm system', 'access control',
        'fire hose', '消防', '灭火器', '安防', '监控',
    ], hs=['8424', '8531', '8530'], nkw=['fire', 'security', 'alarm', 'safe']),

    dict(name='光伏储能与电源', kw=[
        'solar', 'solar panel', 'solar panels', 'solar collector', 'solar water heater',
        'solar battery', 'photovoltaic', 'inverter', 'energy storage', 'lithium battery',
        'battery', 'batteries', '光伏', '太阳能', '储能', '锂电池', '逆变器', '充电桩', '电池',
    ], hs=['8541', '8501', '8504', '8507'], nkw=['solar', 'energy', 'battery', 'power', 'pv']),

    dict(name='印刷与表面处理', kw=[
        'printing', 'print', 'screen printing', 'offset printing', 'sublimation', 'dtf',
        'heat transfer', 'embossing powder', 'glitter powder', 'glitter shaker', 'pad printing',
        'uv coating', 'plating', 'electroplating', 'anodizing', 'powder coating', '印刷', '印花',
        '烫金', '闪粉', '电镀', '喷涂',
    ], hs=['3215', '8443', '4911', '3810'], nkw=['print', 'coating', 'plating']),

    dict(name='珠宝饰品与手表', kw=[
        'jewelry', 'jewellery', 'jewelry box', 'watch', 'watches', 'bracelet', 'necklace',
        'earring', 'earrings', 'pendant', 'gold', 'silver', 'pearl', 'key ring', 'key chain',
        'keychain', 'keychains', 'jewelry button', '珠宝', '首饰', '手表', '钥匙扣', '饰品',
        '项链', '手链',
    ], hs=['7113', '7116', '7117', '9101', '9102', '9111', '8308'], nkw=['jewel', 'gold',
        'silver', 'watch', 'gift', 'key']),

    dict(name='运动户外与休闲', kw=[
        'camping', 'camping chair', 'camping light', 'tent', 'tents', 'canopy', 'canopy tent',
        'canopy top', 'outdoor', 'outdoor furniture', 'sport', 'sports', 'sporting', 'yoga',
        'fitness', 'gym', 'dumbbell', 'treadmill', 'hockey', 'hockey laces', 'ski', 'surfboard',
        'fishing', 'hunting', 'trampoline', 'slackline', 'weight bag', 'stake kit', 'stake laces',
        'party supplies', '户外', '帐篷', '露营', '运动', '健身', '瑜伽', '渔具', '遮阳',
    ], hs=['9506', '9507', '6306', '6601', '6603'], nkw=['sport', 'outdoor', 'camp', 'fitness',
        'gym', 'party']),

    dict(name='皮革与合成革', kw=[
        'leather', 'pu leather', 'pvc leather', 'faux leather', 'synthetic leather',
        'microfiber leather', 'vegan leather', 'artificial leather', 'patent leather', 'suede',
        'leather fabric', '皮革', '人造革', '合成革', '真皮',
    ], hs=['4104', '4107', '4112', '4113', '5903', '5906'], nkw=['leather', 'hide', 'skin']),

    dict(name='服装辅料与配件', kw=[
        'button', 'buttons', 'plastic button', 'metal button', 'resin button', 'polyester button',
        'wood button', 'wooden button', 'shell button', 'pearl button', 'coconut button',
        'jeans button', 'snap button', 'horn toggle', 'zipper', 'zippers', 'buckle', 'buckles',
        'hook', 'hooks', 'woven label', 'tape', 'tapes', 'webbing', 'ribbon', 'thread', 'yarn',
        'clothes button', 'fabric button', 'leather button', 'enamel button', 'metal tip',
        '纽扣', '拉链', '辅料', '织带', '丝带', '纱线', '扣子',
    ], hs=['9606', '9607', '5806', '5807', '5810', '6217', '7319', '8308'],
       nkw=['button', 'zipper', 'trim', 'accessor', 'label']),

    dict(name='无纺布与产业用纺织', kw=[
        'non woven', 'nonwoven', 'non-woven', 'spunbond', 'meltblown', 'felt', 'geotextile',
        'filter cloth', 'hair cover', 'protective clothing fabric', '无纺布', '熔喷', '土工布',
        '无纺',
    ], hs=['5601', '5602', '5603', '5911'], nkw=['nonwoven', 'textile', 'fabric']),

    dict(name='玻璃与器皿', kw=[
        'glassware', 'glass vase', 'glass jar', 'glass bottle', 'glass cup', 'drinking glass',
        'glass panel', 'glass cutting', 'glass machine', '玻璃', '花瓶', '玻璃瓶', '玻璃杯',
    ], hs=['7010', '7013', '7014', '7018', '7009'], nkw=['glass']),

    dict(name='金属包装与容器', kw=[
        'metal jar', 'aluminum jar', 'aluminium jar', 'aluminum bottle', 'tin can', 'tin box',
        'aerosol can', 'metal tin', 'metal box', 'metal container', 'gas cylinder',
        '金属罐', '铝罐', '铁罐', '气瓶',
    ], hs=['7310', '7612', '7613', '7615'], nkw=['metal', 'can', 'tin', 'jar']),

    dict(name='烟草与电子烟', kw=[
        'e cigarette', 'ecigarette', 'electronic cigarette', 'electronic cigarettes', 'vape',
        'vapes', 'disposable vape', 'vape pen', 'vaporizer', 'atomizer', 'e liquid', 'vape juice',
        '电子烟', '雾化器', '烟油', '烟具',
    ], hs=['2403', '2404', '8543'], nkw=['vape', 'cigarette', 'tobacco', 'smoke']),

    dict(name='网络营销与电商服务', kw=[
        'e commerce', 'ecommerce', 'cross border', 'cross-border', 'amazon seller', 'shopify',
        'dropshipping', 'digital marketing', 'seo', 'saas', 'software', 'it service',
        'app development', 'web design', 'localization', '电商', '跨境电商', '软件', '互联网',
        '营销',
    ], hs=[], nkw=['tech', 'digital', 'software', 'media', 'ecommerce', 'marketing']),

    dict(name='物流货代与贸易服务', kw=[
        'freight forwarder', 'freight forwarding', 'logistics', 'shipping', 'shipping line',
        'courier', 'delivery', '3pl', 'customs broker', 'warehouse', 'trading company',
        'importer', 'exporter', 'import export', 'sourcing agent', 'procurement', 'purchasing',
        'wholesale', 'distributor', 'retailer', '货代', '物流', '报关', '供应链', '进出口',
        '贸易', '采购', '批发', '分销',
    ], hs=[], nkw=['logistic', 'freight', 'shipping', 'trade', 'trading', 'import', 'export',
        'supply', 'sourcing', 'procurement', 'wholesale', 'distributor', 'retail']),

    dict(name='电线电缆与电气元件', kw=[
        'cable', 'cables', 'wire', 'wires', 'wiring', 'wiring harness', 'cable assembly',
        'cable assemblies', 'connector', 'connectors', 'terminal', 'terminals', 'plug', 'socket',
        'switch', 'switches', 'circuit breaker', 'breaker', 'transformer', 'pcb', 'pcb board',
        'circuit board', 'electric motor', 'motor', 'motors', 'generator', 'alternator',
        'electric cable', 'power cord', 'extension cord', 'charger', 'adapter', 'inverter',
        'electrico', 'electricos', 'cable electrico', 'alambre', 'motor electrico',
        '电线', '电缆', '线束', '插头', '插座', '开关', '断路器', '变压器', '电路板',
        '电机', '发电机', '电源线', '充电器', '逆变器', '连接器',
    ], hs=['8544', '8536', '8535', '8501', '8504', '8534', '8537'],
       nkw=['cable', 'wire', 'electric', 'electrico', 'motor', 'power']),

    dict(name='钢铁与金属材料', kw=[
        'steel', 'stainless steel', 'carbon steel', 'steel coil', 'steel plate', 'steel sheet',
        'steel pipe', 'steel tube', 'steel bar', 'steel rod', 'steel wire', 'iron', 'cast iron',
        'aluminum', 'aluminium', 'aluminum alloy', 'copper', 'brass', 'zinc', 'alloy', 'billet',
        'ingot', 'metal sheet', 'metal plate', 'metal bar', 'scrap metal', 'acero', 'hierro',
        'aluminio', 'cobre', 'metal', 'plancha', 'barra', 'perfil',
        '钢材', '不锈钢', '钢板', '钢管', '钢卷', '圆钢', '铁', '铝', '铝材', '铜', '合金',
        '金属材料', '金属板', '型材',
    ], hs=['7201', '7202', '7203', '7204', '7206', '7207', '7208', '7209', '7210', '7211',
           '7213', '7214', '7215', '7216', '7217', '7218', '7219', '7220', '7221', '7222',
           '7223', '7224', '7225', '7226', '7227', '7228', '7229', '7301', '7302', '7304',
           '7305', '7306', '7407', '7408', '7601', '7604', '7605', '7606', '7608'],
       nkw=['steel', 'metal', 'iron', 'aluminum', 'aluminium', 'acero', 'alloy', 'copper']),

    dict(name='木制品与托盘', kw=[
        'wood', 'wooden', 'plywood', 'timber', 'lumber', 'wooden pallet', 'wood pallet',
        'pallet', 'pallets', 'wooden crate', 'wooden box', 'wooden furniture part', 'veneer',
        'particle board', 'mdf', 'wooden door', 'wooden floor', 'madera', 'palet', 'tarima',
        '木制品', '木材', '木托盘', '托盘', '胶合板', '木箱', '密度板', '木门', '木地板',
    ], hs=['4401', '4403', '4407', '4408', '4409', '4410', '4411', '4412', '4413', '4415',
           '4418', '4420', '4421'],
       nkw=['wood', 'timber', 'lumber', 'pallet', 'madera']),
]

# 多语种补充词（西语/葡语提单里高频，补进已有行业）
EXTRA_KW = {
    '服装与面料': ['algodon', 'poliester', 'poliester', 'tejido', 'tejidos', 'tela', 'textil',
                   'confeccion', 'camisa', 'camisas', 'pantalon', 'ropa', 'prenda', 'vestido',
                   'poliester algodon', 'fibra textil'],
    '鞋类与鞋材': ['calzado', 'zapato', 'zapatos', 'tenis', 'sandalia'],
    '箱包与手袋': ['bolso', 'bolsos', 'maleta', 'mochila', 'cartera'],
    '家具': ['mueble', 'muebles', 'silla', 'sillas', 'mesa', 'cama', 'sofa', 'colchon',
             'armario', 'estante'],
    '玩具与婴童用品': ['juguete', 'juguetes', 'muñeca', 'bebe', 'coche para bebe',
                       'carrito de bebe'],
    '个护卫生用品': ['toallita', 'toallitas', 'toallitas humedas', 'pañal', 'pañales',
                    'pantalones pull up', 'papel higienico', 'compresa', 'tampon'],
    '纸类包装与纸制品': ['papel', 'carton', 'caja de carton', 'servilleta', 'toalla de papel'],
    '塑料制品与注塑': ['plastico', 'plasticos', 'polietileno', 'polipropileno', 'resina',
                      'granza', 'envase'],
    '硅胶与橡胶制品': ['caucho', 'goma', 'silicona', 'hule'],
    '玻璃与器皿': ['vidrio', 'cristal', 'vaso', 'botella'],
    '五金工具与紧固件': ['tornillo', 'tornillos', 'tuerca', 'arandela', 'herramienta',
                        'herramientas', 'llave', 'clavo'],
    '泵阀管件与流体设备': ['bomba', 'bombas', 'valvula', 'tuberia', 'manguera', 'conexion'],
    '机械加工与机床': ['maquina', 'maquinas', 'maquinaria', 'aparato', 'aparatos', 'equipo',
                      'equipos', 'industria'],
    '汽车及配件': ['automovil', 'vehiculo', 'autoparte', 'autopartes', 'repuesto', 'llanta'],
    '食品与饮料': ['alimento', 'alimentos', 'comestible', 'bebida', 'jugo', 'azucar', 'cafe'],
    '化工与精细化工': ['quimico', 'quimicos', 'producto quimico', 'acido', 'solvente'],
    '美容化妆与个护': ['cosmetico', 'cosmeticos', 'perfume', 'shampoo', 'jabon', 'crema',
                      'maquillaje'],
    '医疗器械与健康护理': ['medico', 'medicos', 'quirurgico', 'instrumental', 'hospital'],
    '金属包装与容器': ['lata', 'latas', 'envase metalico', 'aluminio container'],
}

for _ind in INDUSTRIES:
    extra = EXTRA_KW.get(_ind['name'])
    if extra:
        _ind['kw'] = list(_ind['kw']) + [w for w in extra if w not in _ind['kw']]

# 允许“宠物/垃圾袋”专用标签
PET_INDUSTRIES = {'宠物用品', '宠物食品'}
TRASH_TAG_KW = [
    'trash bag', 'trash bags', 'garbage bag', 'garbage bags', 'refuse sack', 'bin liner',
    'bin bag', 'rubbish bag', 'waste bag', 'polybag', 'plastic bag', 'plastic bags',
    'compostable bag', 'biodegradable bag', 'dog poop bag', 'poop bag', 'trash can liner',
    'garbage sack', 'heavy duty bag', '垃圾袋', '塑料袋', '连卷袋',
]

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9&'\-\.]*")
_CJK_RE = re.compile(r'[\u4e00-\u9fff]')

_TOKEN_MAP = {}   # token -> [(idx, weight)]
_PHRASE_MAP = []  # (phrase, idx)
for i, ind in enumerate(INDUSTRIES):
    for t in ind['kw']:
        t = t.lower().strip()
        if not t:
            continue
        if ' ' in t or _CJK_RE.search(t):
            _PHRASE_MAP.append((t, i))
        else:
            _TOKEN_MAP.setdefault(t, []).append(i)

_NAME_TOKEN_MAP = {}
for i, ind in enumerate(INDUSTRIES):
    for t in ind.get('nkw', []):
        t = t.lower().strip()
        if t:
            _NAME_TOKEN_MAP.setdefault(t, []).append(i)

_HS_MAP = {}
for i, ind in enumerate(INDUSTRIES):
    for h in ind.get('hs', []):
        _HS_MAP.setdefault(h[:4], []).append(i)

_HS_RE = re.compile(r'\b(\d{4,10})\b')
_PHRASE_IDX = {}
for ph, i in _PHRASE_MAP:
    _PHRASE_IDX.setdefault(ph, []).append(i)

# ---- 短语首词预筛索引（性能优化 第2项）----
# 语义不变：仍然对每个“真子串命中”的短语做 ph in text，只是先用 6 字符首片段定位
# 可能命中的位置，避免每个文本都跑满 1130 条 in 判断。
# 等价性：若 ph 出现在 text 的位置 pos，则 ph[:6] == text[pos:pos+6]（ph 长度>6），
# 或 ph 是 text[pos:pos+6] 的前缀（ph 长度<=6）；因此按 6 字符片段建桶不会漏。
_PH_SEQ = {}          # phrase -> 原始遍历序号
_PAIR_SEQ = {}        # (phrase, idx) -> 原始遍历序号（保证浮点累加顺序与原实现逐位一致）
_PH6 = {}             # 前 6 字符 -> [phrase...]
_PH_SHORT = []        # 长度 <= 6 的短语（需要前缀匹配）
_PH_KEYS = set()
_seq = 0
for ph, _i in _PHRASE_MAP:
    if ph not in _PH_SEQ:
        _PH_SEQ[ph] = len(_PH_SEQ)
        k = ph[:6]
        _PH6.setdefault(k, []).append(ph)
        _PH_KEYS.add(k)
        if len(ph) <= 6:
            _PH_SHORT.append(ph)
    _PAIR_SEQ[(ph, _i)] = _seq
    _seq += 1
_PH_KEY_RE = re.compile('(?=(?:%s))' % '|'.join(
    re.escape(k) for k in sorted(_PH_KEYS, key=len, reverse=True)))
_PH_BUCKETS = {}      # 6 片段 -> 候选短语（带缓存，跨公司复用）


def _ph_bucket(k):
    b = _PH_BUCKETS.get(k)
    if b is None:
        b = list(_PH6.get(k, ()))
        if _PH_SHORT:
            b.extend(ph for ph in _PH_SHORT if k.startswith(ph) and ph not in b)
        if len(_PH_BUCKETS) < 200000:
            _PH_BUCKETS[k] = b
    return b


def _ph_pairs(text, allow=None):
    """返回 (原始序号, 行业下标) 列表：只收录在 text 中真实出现的短语（in 复核），
    按原始 _PHRASE_MAP 遍历顺序排序，保证得分累加顺序与原实现一致。"""
    seen = set()
    for m in _PH_KEY_RE.finditer(text):
        k = text[m.start():m.start() + 6]
        for ph in _ph_bucket(k):
            if ph in seen:
                continue
            if allow is not None and not allow(ph):
                continue
            if ph in text:
                seen.add(ph)
    if not seen:
        return ()
    pairs = [(_PAIR_SEQ[(ph, i)], i) for ph in seen for i in _PHRASE_IDX.get(ph, ())]
    pairs.sort()
    return pairs


def _add(score, i, w):
    score[i] = score.get(i, 0.0) + w


def classify(product_text='', hs_text='', name='', file_kw='', limit=3, min_score=1.2):
    """返回 (industries[(name,score)], top_score)；industries 可能为空"""
    score = {}
    pt = (product_text or '').lower()
    if pt:
        toks = set(_WORD_RE.findall(pt))
        for t in toks:
            hits = _TOKEN_MAP.get(t)
            if hits:
                for i in hits:
                    _add(score, i, 1.0)
            # 复合词 如 t-shirt / e-cigarette / non-woven
            if ('-' in t or '.' in t):
                for part in re.split(r'[-.]', t):
                    hits = _TOKEN_MAP.get(part)
                    if hits and len(part) > 3:
                        for i in hits:
                            _add(score, i, 0.6)
        for _s, i in _ph_pairs(pt):
            _add(score, i, 1.6)
    if hs_text:
        for m in _HS_RE.finditer(hs_text):
            code = m.group(1)
            for i in _HS_MAP.get(code[:4], []):
                _add(score, i, 2.4)
    if name:
        nt = (name or '').lower()
        ntok = set(_WORD_RE.findall(nt))
        for t in ntok:
            for i in _NAME_TOKEN_MAP.get(t, []):
                _add(score, i, 1.0)
        for _s, i in _ph_pairs(nt, lambda p: ' ' in p and len(p) > 6):
            _add(score, i, 0.8)
    if file_kw:
        fk = (file_kw or '').lower()
        for _s, i in _ph_pairs(fk):
            _add(score, i, 0.5)
        for t in set(_WORD_RE.findall(fk)):
            for i in _TOKEN_MAP.get(t, []):
                _add(score, i, 0.4)

    if not score:
        return [], 0.0
    ranked = sorted(score.items(), key=lambda x: -x[1])
    top = ranked[0][1]
    out = []
    for i, s in ranked:
        if s < min_score:
            continue
        if s < top * 0.55:
            break
        out.append((INDUSTRIES[i]['name'], s))
        if len(out) >= limit:
            break
    return out, top


def has_trash_kw(txt):
    t = (txt or '').lower()
    return any(k in t for k in TRASH_TAG_KW)


STORE_KW = ['pet shop', 'pet store', 'pet supply', 'pet supplies', 'pet center', 'pet centre',
            'petland', 'petco', 'petsmart', 'pet boutique', 'pet outlet', 'pet market',
            'animal house', '宠物店', '宠物商店', '宠物用品店']


# ---------------- 公司性质判定 ----------------
# (标签, 优先级权重, 关键词) —— 公司名命中记 1.0，产品文本 0.55，来源文件名 0.35
TYPE_RULES = [
    ('制造商', 1.00, [
        'manufacturer', 'manufacturing', 'manufacture', 'manufactory', 'factory', 'factories',
        'mfg', 'oem', 'odm', 'producer', 'production', 'plant', 'mill', 'foundry', 'works',
        'industries', 'industrial', 'fabricator', 'fabrication', 'assembly', '制造', '工厂',
        '实业', '生产', '加工厂']),
    ('连锁店', 0.95, [
        'chain store', 'chain stores', 'retail chain', 'supermarket', 'hypermarket',
        'department store', 'convenience store', 'drugstore', 'petco', 'petsmart', 'petland',
        'walmart', 'costco', 'carrefour', 'tesco', '连锁', '商超', '超市', '百货', '卖场',
        '大卖场']),
    ('进出口贸易商', 0.88, [
        'import', 'imports', 'importer', 'importers', 'export', 'exports', 'exporter',
        'exporters', 'trading', 'trade co', 'trade company', 'trading co', 'trading company',
        'intl trading', 'international trading', 'exim', 'ent trading', 'import export',
        'imports exports', '进出口', '国际贸易', '外贸', '贸易', '外贸公司']),
    ('批发商', 0.78, [
        'wholesale', 'wholesaler', 'wholesalers', 'distributor', 'distributors', 'distribution',
        'stockist', 'reseller', '批发', '经销商', '分销', '代理商']),
    ('零售商', 0.70, [
        'retail', 'retailer', 'retailers', 'store', 'stores', 'shop', 'shops', 'outlet',
        'e-commerce', 'ecommerce', 'online store', 'amazon', 'ebay', 'etsy', 'pet shop',
        'pet store', '零售', '商店', '门店', '网店', '旗舰店']),
]

TYPE_PRIORITY = {'制造商': 0, '连锁店': 1, '进出口贸易商': 2, '批发商': 3, '零售商': 4}


def _kw_hit(kw, text):
    if not text:
        return False
    if _CJK_RE.search(kw):
        return kw in text
    if ' ' in kw:
        return kw in text
    return re.search(r'(?<![a-z])' + re.escape(kw) + r'(?![a-z])', text) is not None


def classify_type(name='', product_text='', file_kw='', has_records=False):
    """返回 (主性质, 全部性质(;分隔), 判定依据关键词)"""
    nm = (name or '').lower()
    pt = (product_text or '').lower()[:4000]
    fk = (file_kw or '').lower()
    scores, evs = {}, {}
    # 性能优化 第2项：先用 C 速度的 in 做必要前置判断，只有子串存在时才走正则，
    # 判定结果与原来逐条 _kw_hit 完全一致（正则命中必然要求字面出现）。
    def hit(kw, t):
        return bool(t) and kw in t and _kw_hit(kw, t)

    for label, prio, kws in TYPE_RULES:
        s, ev = 0.0, []
        for kw in kws:
            if hit(kw, nm):
                s += 1.0 * prio
                ev.append(kw)
            elif hit(kw, pt):
                s += 0.55 * prio
                ev.append(kw)
            elif hit(kw, fk):
                s += 0.35 * prio
                ev.append(kw)
        if s >= 0.3:
            scores[label] = s
            evs[label] = ev
    if not scores:
        if has_records:
            return '进出口贸易商', '进出口贸易商', ''
        return '未判定', '', ''
    labels = sorted(scores, key=lambda k: (-scores[k], TYPE_PRIORITY[k]))
    primary = labels[0]
    return primary, ';'.join(labels), ';'.join(evs[primary][:6])


def classify_any(product_text='', hs_text='', name='', file_kw=''):
    """兜底分类：门槛放到 0.3，尽量给每家公司一个行业名"""
    out, _ = classify(product_text, hs_text, name, file_kw, limit=1, min_score=0.3)
    return out[0][0] if out else ''
