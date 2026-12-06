#import <Foundation/Foundation.h>
#import <CoreText/CoreText.h>
#import <CoreGraphics/CoreGraphics.h>
static NSAttributedString *styled(NSString *s,CGFloat size,BOOL mono){
 CTFontRef f=CTFontCreateWithName(mono?CFSTR("Menlo"):CFSTR("Helvetica"),size,NULL);
 NSAttributedString *result=[[NSAttributedString alloc]initWithString:s attributes:@{(__bridge NSString*)kCTFontAttributeName:(__bridge id)f}];
 CFRelease(f);return result;
}
static NSArray *wrap(NSString *s){
 NSMutableArray *lines=[NSMutableArray array];
 for(NSString *para in [s componentsSeparatedByString:@"\n"]){
  NSAttributedString *a=styled(para,16.5,YES);
  CTTypesetterRef t=CTTypesetterCreateWithAttributedString((__bridge CFAttributedStringRef)a);
  CFIndex i=0;do{
   CFIndex n=CTTypesetterSuggestLineBreak(t,i,300);
   if(i<(CFIndex)a.length&&n<1)n=1;
   [lines addObject:CFBridgingRelease(CTTypesetterCreateLine(t,CFRangeMake(i,n)))];i+=n;
  }while(i<(CFIndex)a.length);
  CFRelease(t);
 }return lines;
}
static void draw(CGContextRef ctx,CTLineRef line,int y){
 CFArrayRef runs=CTLineGetGlyphRuns(line);
 BOOL rtl=CFArrayGetCount(runs)&&(CTRunGetStatus(CFArrayGetValueAtIndex(runs,0))&kCTRunStatusRightToLeft);
 CGContextSetTextPosition(ctx,10+MAX(0,CTLineGetPenOffsetForFlush(line,rtl?1:0,300)),y);CTLineDraw(line,ctx);
}
static void label(CGContextRef ctx,NSString *s,int y,int size){
 CTLineRef line=CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)styled(s,size,NO));
 CTLineRef trunc=CTLineCreateTruncatedLine(line,300,kCTLineTruncationEnd,NULL);
 draw(ctx,trunc?trunc:line,y);if(trunc)CFRelease(trunc);CFRelease(line);
}
static NSString *frame(NSString *title,NSArray *rows,NSString *footer){
 unsigned char pix[76800],bits[9600]={0};memset(pix,255,sizeof(pix));
 CGColorSpaceRef space=CGColorSpaceCreateDeviceGray();CGContextRef c=CGBitmapContextCreate(pix,320,240,8,320,space,kCGImageAlphaNone);
 CGContextSetGrayFillColor(c,0,1);label(c,title,217,18);
 for(NSUInteger i=0;i<rows.count;i++)draw(c,(__bridge CTLineRef)rows[i],185-(int)i*23);
 CGContextFillRect(c,CGRectMake(10,208,300,1));CGContextFillRect(c,CGRectMake(10,31,300,1));label(c,footer,10,15);
 CGContextRelease(c);CGColorSpaceRelease(space);
 for(int i=0;i<76800;i++)if(pix[i]<160)bits[i/8]|=128>>(i%8);
 return [[NSData dataWithBytes:bits length:sizeof(bits)]base64EncodedStringWithOptions:0];
}
int main(void){@autoreleasepool{
 NSDictionary *p=[NSJSONSerialization JSONObjectWithData:[[NSFileHandle fileHandleWithStandardInput]readDataToEndOfFile] options:0 error:nil];
 NSMutableArray *out=[NSMutableArray array];NSArray *rows=wrap(p[@"body"]),*choices=p[@"choices"];
 for(NSUInteger i=0;i<rows.count;i+=7)[out addObject:frame(p[@"title"],[rows subarrayWithRange:NSMakeRange(i,MIN(7,rows.count-i))],[NSString stringWithFormat:@"Read %lu/%lu     Next →",1+i/7,(rows.count+6)/7])];
 for(NSUInteger i=0;i<choices.count;i++)[out addObject:frame([NSString stringWithFormat:@"Reply %lu/%lu · %@",i+1,choices.count,p[@"title"]],wrap(choices[i]),@"← →  Choose       OK  Review       Back")];
 NSData *d=[NSJSONSerialization dataWithJSONObject:out options:0 error:nil];fwrite(d.bytes,1,d.length,stdout);
}return 0;}
