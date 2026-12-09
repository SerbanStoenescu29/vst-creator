#include "PluginEditor.h"

SimpleDelayAudioProcessorEditor::SimpleDelayAudioProcessorEditor(SimpleDelayAudioProcessor& p)
    : juce::AudioProcessorEditor(&p), processor(p)
{
    // Title
    titleLabel.setText("SimpleDelay", juce::dontSendNotification);
    titleLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(titleLabel);

    // Delay Time Slider
    delayTimeSlider.setSliderStyle(juce::Slider::Rotary);
    delayTimeSlider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 60, 20);
    addAndMakeVisible(delayTimeSlider);

    // Delay Time Label
    delayTimeLabel.setText("Delay (ms)", juce::dontSendNotification);
    delayTimeLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(delayTimeLabel);

    // Attach slider to parameter
    delayTimeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "delayTime", delayTimeSlider);

    setSize(300, 250);
}

void SimpleDelayAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colours::darkgrey);
}

void SimpleDelayAudioProcessorEditor::resized()
{
    auto bounds = getLocalBounds();

    // Title at top
    titleLabel.setBounds(bounds.removeFromTop(50));

    // Slider in center
    auto sliderArea = bounds.withSizeKeepingCentre(150, 150);
    delayTimeSlider.setBounds(sliderArea);

    // Label below slider
    delayTimeLabel.setBounds(bounds.removeFromBottom(30));
}
